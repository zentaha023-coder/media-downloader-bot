import os, re, asyncio, tempfile, shutil, subprocess, glob
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
import yt_dlp

URL_RE=re.compile(r'https?://\S+')
pending={}

def probe(url):
    opts={'quiet':True,'no_warnings':True,'skip_download':True,'noplaylist':True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(url,download=False)

async def start(update:Update,ctx:ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        'أهلاً بيك 👋\nابعت لينك فيديو أو صورة أو موسيقى من يوتيوب أو تيك توك أو إنستا أو غيره، '
        'وأعرض لك الجودات المتاحة: فيديو بجودات مختلفة، أو صوت بس، أو الصورة بس من غير موسيقى.\n\n'
        '⚠️ حمّل بس المحتوى بتاعك أو اللي معاك حق تحميله، واحترم حقوق النشر وشروط كل منصة.')

async def on_link(update:Update,ctx:ContextTypes.DEFAULT_TYPE):
    m=URL_RE.search(update.message.text or '')
    if not m:
        await update.message.reply_text('ابعت لينك صحيح يبدأ بـ http'); return
    url=m.group(0); pending[update.effective_user.id]=url
    await update.message.reply_text('بفحص اللينك... ⏳')
    try:
        info=await asyncio.to_thread(probe,url)
    except Exception:
        await update.message.reply_text('معرفتش أقرأ اللينك ده. ممكن يكون خاص، أو المنصة مانعة، أو اللينك غلط.'); return
    title=(info.get('title') or 'بدون عنوان')[:80]
    heights=sorted({f.get('height') for f in info.get('formats',[]) if f.get('height') and f.get('vcodec') not in (None,'none')},reverse=True)
    buttons=[]
    for h in heights[:6]:
        buttons.append([InlineKeyboardButton(f'🎬 فيديو {h}p',callback_data=f'v:{h}')])
    if not heights:
        buttons.append([InlineKeyboardButton('🎬 فيديو بأفضل جودة',callback_data='v:best')])
    buttons.append([InlineKeyboardButton('🎵 صوت / موسيقى MP3',callback_data='a')])
    buttons.append([InlineKeyboardButton('🖼️ الصورة بس (من غير موسيقى)',callback_data='img')])
    await update.message.reply_text(f'📌 {title}\nاختار اللي عاوزه:',reply_markup=InlineKeyboardMarkup(buttons))

async def download_and_send(update,ctx,mode):
    q=update.callback_query; await q.answer()
    url=pending.get(update.effective_user.id)
    if not url:
        await q.message.reply_text('ابعت اللينك من جديد.'); return
    await q.message.reply_text('بحمّل... ⏳')
    tmp=tempfile.mkdtemp()
    try:
        if mode=='img':
            def run_gallery():
                subprocess.run(['gallery-dl','-d',tmp,'--no-mtime',url],check=False,capture_output=True,timeout=120)
            await asyncio.to_thread(run_gallery)
            imgs=[]
            for ext in ('jpg','jpeg','png','webp'):
                imgs+=glob.glob(tmp+f'/**/*.{ext}',recursive=True)
            if imgs:
                sent=0
                for img in sorted(imgs)[:10]:
                    if os.path.getsize(img)<=50*1024*1024:
                        with open(img,'rb') as fh: await q.message.reply_photo(fh)
                        sent+=1
                if sent: return
            opts={'skip_download':True,'writethumbnail':True,'outtmpl':tmp+'/media.%(ext)s','noplaylist':True,'quiet':True}
        elif mode=='a':
            opts={'format':'bestaudio/best','outtmpl':tmp+'/media.%(ext)s','noplaylist':True,'quiet':True,
                  'postprocessors':[{'key':'FFmpegExtractAudio','preferredcodec':'mp3','preferredquality':'192'}]}
        else:
            h=mode.split(':')[1]
            fmt='bestvideo+bestaudio/best' if h=='best' else f'bestvideo[height<={h}]+bestaudio/best[height<={h}]/best'
            opts={'format':fmt,'merge_output_format':'mp4','outtmpl':tmp+'/media.%(ext)s','noplaylist':True,'quiet':True}
        def run():
            with yt_dlp.YoutubeDL(opts) as ydl: ydl.download([url])
        await asyncio.to_thread(run)
        files=[os.path.join(tmp,f) for f in os.listdir(tmp) if os.path.isfile(os.path.join(tmp,f))]
        if not files: raise RuntimeError('no file')
        path=max(files,key=os.path.getsize)
        if os.path.getsize(path)>50*1024*1024:
            await q.message.reply_text('الملف أكبر من 50 ميجا، حد تيليجرام للبوتات. اختار جودة أقل.'); return
        with open(path,'rb') as fh:
            if mode=='a': await q.message.reply_audio(fh)
            elif mode=='img': await q.message.reply_photo(fh)
            else: await q.message.reply_video(fh,supports_streaming=True)
    except Exception:
        await q.message.reply_text('التحميل فشل. ممكن المحتوى محمي أو خاص أو المنصة مانعة التحميل.')
    finally:
        shutil.rmtree(tmp,ignore_errors=True)

async def on_choice(update:Update,ctx:ContextTypes.DEFAULT_TYPE):
    await download_and_send(update,ctx,update.callback_query.data)

def main():
    token=os.environ.get('TELEGRAM_BOT_TOKEN')
    if not token: raise SystemExit('حط التوكن في متغير البيئة TELEGRAM_BOT_TOKEN')
    app=Application.builder().token(token).build()
    app.add_handler(CommandHandler('start',start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND,on_link))
    app.add_handler(CallbackQueryHandler(on_choice))
    app.run_polling()

if __name__=='__main__': main()
