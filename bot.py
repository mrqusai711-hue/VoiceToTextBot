import secrets
import os
import asyncio
import tempfile


from dotenv import load_dotenv
from google import genai

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,

    ContextTypes,
    filters
)

# ==================================
# 1. تحميل الإعدادات
# ==================================

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

MODEL_NAME = os.getenv(
    "GEMINI_MODEL",
    "gemini-helium"
)

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN غير موجود")

if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY غير موجود")

# الاتصال بـ Gemini
client = genai.Client(
    api_key=GEMINI_API_KEY
)


# ==================================
# 2. تقسيم الرسائل الطويلة
# ==================================

async def send_long_message(message, text):


    limit = 3900

    for i in range(0, len(text), limit):

        await message.reply_text(
            text[i:i + limit]
        )


# ==================================
# 3. الاتصال بالذكاء الاصطناعي
# ==================================

def ask_gemini(prompt):

    response = client.interactions.create(
        model=MODEL_NAME,
        input=[

            {
                "type": "text",
                "text": prompt
            }
        ]
    )

    return response.output_text or "لم يتم إنشاء إجابة."


# ==================================
# 4. تحويل الصوت إلى نص
# ==================================

def convert_audio(path):

    # رفع الملف الصوتي إلى Gemini
    uploaded_file = client.files.upload(

        file=path
    )

    # طلب تحويل الصوت إلى نص
    response = client.interactions.create(
        model=MODEL_NAME,

        input=[
            {
                "type": "text",
                "text": """
قم بتفريغ التسجيل الصوتي إلى نص مكتوب
بدقة عالية.

التعليمات:
1. اكتب الكلام كما نطق به المتحدث.
2. حافظ على اللغة الأصلية للتسجيل.
3. لا تلخص الكلام.
4. لا تضف معلومات من عندك.
5. استخدم علامات الترقيم المناسبة.
6. إذا كان هناك أكثر من متحدث فميز بينهم

عندما يكون ذلك واضحاً.
7. إذا كان جزء من الكلام غير مفهوم فلا تخمنه.
"""
            },
            {
                "type": "audio",
                "uri": uploaded_file.uri,
                "mime_type": uploaded_file.mime_type
            }
        ]
    )

    return response.output_text or ""


# ==================================
# 5. أمر البداية
# ==================================


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    welcome = """
🎙️ مرحباً بك في Voice To Text AI

مساعدك الذكي لتحويل التسجيلات الصوتية
إلى نصوص مكتوبة.

✨ الخدمات المتاحة:

📝 تحويل الصوت إلى نص
📚 تلخيص المحاضرات
❓ إنشاء أسئلة وأجوبة
💡 شرح المحتوى
🤖 سؤال الذكاء الاصطناعي عن التسجيل

أرسل تسجيلاً صوتياً للبدء.

الأوامر:


/summary - تلخيص المحاضرة
/questions - إنشاء أسئلة
/explain - شرح المحاضرة
/ask - اسأل عن التسجيل
/help - المساعدة
"""

    await update.message.reply_text(welcome)


# ==================================
# 6. استقبال الملفات الصوتية
# ==================================

async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):

    message = update.message

    voice = message.voice or message.audio

    if voice is None:
        return

    # الحد الأقصى لهذا الإصدار
    if voice.file_size and voice.file_size > 20 * 1024 * 1024:

        await message.reply_text(
            "حجم التسجيل أكبر من الحد المسموح به (20 MB)."
        )
        return

    await message.reply_text(
        "⏳ استلمت التسجيل.\n"
        "جاري تحويل الصوت باستخدام Gemini..."
    )


    temp_path = None

    try:

        suffix = ".ogg"

        if message.audio and message.audio.file_name:
            _, ext = os.path.splitext(
                message.audio.file_name
            )

            suffix = ext or ".mp3"

        with tempfile.NamedTemporaryFile(
            suffix=suffix,
            delete=False
        ) as temp:

            temp_path = temp.name


        # تنزيل الصوت من تيليجرام
        telegram_file = await context.bot.get_file(
            voice.file_id
        )

        await telegram_file.download_to_drive(
            custom_path=temp_path
        )

        # تحويل الصوت باستخدام Gemini
        text = await asyncio.to_thread(
            convert_audio,
            temp_path
        )

        if not text.strip():

            await message.reply_text(

                "لم أتمكن من استخراج نص من التسجيل."
            )
            return

        # حفظ النص للمستخدم
        context.user_data["last_text"] = text

        await send_long_message(
            message,
            "📝 النص المستخرج:\n\n" + text
        )

        await message.reply_text(
            """
تم تحويل التسجيل بنجاح ✅

اختر الخدمة التي تريدها:

/summary - تلخيص المحاضرة
/questions - إنشاء أسئلة
/explain - شرح المحتوى


أو اكتب سؤالك باستخدام /ask
"""
        )

    except Exception as error:

        print("Audio Error:", repr(error))

        await message.reply_text(
            "حدث خطأ أثناء تحويل الصوت.\n"
            "تأكد من الاتصال ومفتاح Gemini وحاول مجدداً."
        )

    finally:

        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


# ==================================
# 7. تلخيص المحاضرة
# ==================================

async def summary(update: Update, context: ContextTypes.DEFAULT_TYPE):

    text = context.user_data.get("last_text")

    if not text:

        await update.message.reply_text(
            "أرسل تسجيلاً صوتياً أولاً."
        )
        return

    await update.message.reply_text(
        "🤖 جاري تلخيص المحاضرة باستخدام Gemini..."
    )

    prompt = f"""
أنت مساعد تعليمي متخصص.

لخص المحاضرة التالية باللغة العربية.

المطلوب:
1. تحديد عنوان المحاضرة.
2. استخراج الأفكار الرئيسية.
3. توضيح التعريفات المهمة.
4. تنظيم المعلومات بعناوين ونقاط.
5. الحفاظ على المعلومات الأساسية.
6. عدم إضافة معلومات غير موجودة.

نص المحاضرة:

{text}
"""

    try:

        result = await asyncio.to_thread(
            ask_gemini,
            prompt
        )

        await send_long_message(
            update.message,
            "📚 ملخص المحاضرة:\n\n" + result
        )

    except Exception as error:

        print("Summary Error:", repr(error))

        await update.message.reply_text(
            "تعذر إنشاء الملخص."
        )

# ==================================
# 8. إنشاء الأسئلة
# ==================================

async def questions(update: Update, context: ContextTypes.DEFAULT_TYPE):

    text = context.user_data.get("last_text")

    if not text:

        await update.message.reply_text(
            "أرسل تسجيلاً صوتياً أولاً."
        )
        return

    await update.message.reply_text(
        "🤖 جاري إنشاء أسئلة المراجعة..."
    )


    prompt = f"""
من المحاضرة التالية أنشئ:

1. عشرة أسئلة اختيار من متعدد.
2. خمسة أسئلة صح وخطأ.
3. خمسة أسئلة تعريف وشرح.
4. الإجابات الصحيحة لكل سؤال.
5. وضح سبب صحة الإجابة.

اجعل الأسئلة متنوعة ومناسبة للاختبارات الجامعية.

التزم بمحتوى المحاضرة.

المحاضرة:

{text}
"""

    try:

        result = await asyncio.to_thread(
            ask_gemini,
            prompt
        )

        await send_long_message(
            update.message,
            "❓ أسئلة المراجعة:\n\n" + result
        )

    except Exception as error:

        print("Questions Error:", repr(error))

        await update.message.reply_text(
            "تعذر إنشاء الأسئلة."
        )


# ==================================

# 9. شرح المحاضرة
# ==================================

async def explain(update: Update, context: ContextTypes.DEFAULT_TYPE):

    text = context.user_data.get("last_text")

    if not text:

        await update.message.reply_text(
            "أرسل تسجيلاً صوتياً أولاً."
        )
        return

    await update.message.reply_text(
        "🤖 جاري شرح المحاضرة..."
    )

    prompt = f"""

اشرح المحاضرة التالية لطالب جامعي مبتدئ.

المطلوب:
1. شرح الأفكار بطريقة سهلة.
2. توضيح المصطلحات.
3. تقديم أمثلة عملية.
4. ترتيب الشرح بشكل منظم.
5. عدم تجاهل المعلومات المهمة.

اجعل الشرح باللغة العربية.

المحاضرة:

{text}
"""

    try:

        result = await asyncio.to_thread(
            ask_gemini,
            prompt

        )

        await send_long_message(
            update.message,
            "💡 شرح المحاضرة:\n\n" + result
        )

    except Exception as error:

        print("Explain Error:", repr(error))

        await update.message.reply_text(
            "تعذر شرح المحاضرة."
        )


# ==================================
# 10. اسأل الذكاء الاصطناعي
# ==================================


async def ask(update: Update, context: ContextTypes.DEFAULT_TYPE):

    text = context.user_data.get("last_text")

    if not text:

        await update.message.reply_text(
            "أرسل تسجيلاً صوتياً أولاً."
        )
        return

    question = " ".join(context.args)

    if not question:

        await update.message.reply_text(
            "اكتب سؤالك بعد الأمر.\n\n"
            "مثال:\n"
            "/ask ما تعريف الذكاء الاصطناعي؟"

        )
        return

    prompt = f"""
أنت مساعد تعليمي ذكي.

أجب عن سؤال المستخدم بالاعتماد على محتوى المحاضرة.

إذا لم تكن المعلومة موجودة في المحاضرة،
وضح ذلك بوضوح.

المحاضرة:

{text}

سؤال المستخدم:

{question}

أجب باللغة العربية بطريقة واضحة ومبسطة.

"""

    await update.message.reply_text(
        "🤖 Gemini يقوم بتحليل سؤالك..."
    )

    try:

        result = await asyncio.to_thread(
            ask_gemini,
            prompt
        )

        await send_long_message(
            update.message,
            "💬 الإجابة:\n\n" + result
        )

    except Exception as error:

        print("Ask Error:", repr(error))


        await update.message.reply_text(
            "حدث خطأ أثناء الإجابة."
        )


# ==================================
# 11. أمر المساعدة
# ==================================

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):

    await update.message.reply_text(
        """
🎙️ Voice To Text AI

الأوامر:

/start - بدء البوت
/summary - تلخيص المحاضرة
/questions - إنشاء الأسئلة
/explain - شرح المحاضرة
/ask - اسأل عن التسجيل
/help - المساعدة

أرسل تسجيلاً صوتياً لاستخدام الخدمات.
"""
    )



# ==================================
# 12. تشغيل البوت على Render أو محلياً
# ==================================

def main():

    app = Application.builder().token(
        BOT_TOKEN
    ).build()

    # تسجيل الأوامر
    

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("summary", summary))
    app.add_handler(CommandHandler("questions", questions))
    app.add_handler(CommandHandler("explain", explain))
    app.add_handler(CommandHandler("ask", ask))

    # استقبال التسجيلات الصوتية
    app.add_handler(
        MessageHandler(

            filters.VOICE | filters.AUDIO,
            handle_voice
        )
    )

    render_url = os.getenv("RENDER_EXTERNAL_URL")

    if render_url:

        # إعداد Webhook على Render
        port = int(os.getenv("PORT", "10000"))

        webhook_path = secrets.token_urlsafe(24)
        webhook_secret = secrets.token_urlsafe(32)

        webhook_url = (
            render_url.rstrip("/")
            + "/"

            + webhook_path
        )

        print("Starting bot with Render Webhook...")

        app.run_webhook(
            listen="0.0.0.0",
            port=port,
            url_path=webhook_path,
            webhook_url=webhook_url,
            secret_token=webhook_secret,
            allowed_updates=Update.ALL_TYPES
        )

    else:

        # التشغيل المحلي من الكمبيوتر
        print("Starting bot with Polling...")

        app.run_polling()


if __name__ == "__main__":
    main()

