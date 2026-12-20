// Reviewed static UI text. No remote translator, fingerprinting, or runtime dependencies.
export const languages=Object.freeze({ar:'العربية',de:'Deutsch',en:'English',es:'Español',fr:'Français',hi:'हिन्दी',id:'Bahasa Indonesia',it:'Italiano',ja:'日本語',ko:'한국어',nl:'Nederlands',pl:'Polski',pt:'Português',ru:'Русский',tr:'Türkçe',uk:'Українська',vi:'Tiếng Việt',zh:'中文'});
const columns='language title lead personal plan speak try tools today work research finance health company signin google email telegram close send attach prompt profile example back changeFailed'.split(' ');
const data={
 en:'Language|How can I help today?|Type or say what’s on your mind.|Get things off your mind|Help me plan tomorrow.|Start talking|Try in chat|All tools and examples|My day|Get work done|Research|My finances|Health|Company|Sign in or register|Continue with Google|Continue by email|Continue with Telegram|Close|Send message|Attach a file|Tell Velia what you have in mind…|My profile|Example|Back to chat|Couldn’t save the language. Try again.',
 ru:'Язык|Чем могу помочь сегодня?|Напиши или скажи, что у тебя на уме.|Не держи всё в голове|Помоги мне спланировать завтрашний день.|Начать разговор|Попробовать в чате|Все инструменты и примеры|Мой день|Выполнить работу|Исследования|Мои финансы|Здоровье|Компания|Вход и регистрация|Продолжить с Google|Продолжить по почте|Продолжить через Telegram|Закрыть|Отправить сообщение|Прикрепить файл|Расскажи Велии, что задумал…|Мой профиль|Пример|К диалогу|Не удалось сохранить язык. Попробуй ещё раз.',
 ar:'اللغة|كيف يمكنني مساعدتك اليوم؟|اكتب أو قل ما يدور في بالك.|لا تحمل كل شيء في ذهنك|ساعدني في التخطيط ليوم غد.|ابدأ المحادثة|جرّب في الدردشة|كل الأدوات والأمثلة|يومي|إنجاز العمل|البحث|أموالي|الصحة|الشركة|تسجيل الدخول أو إنشاء حساب|المتابعة باستخدام Google|المتابعة بالبريد الإلكتروني|المتابعة باستخدام Telegram|إغلاق|إرسال الرسالة|إرفاق ملف|أخبر فيليا بما تفكّر فيه…|ملفي الشخصي|مثال|العودة إلى الدردشة|تعذّر حفظ اللغة. حاول مرة أخرى.',
 de:'Sprache|Wie kann ich dir heute helfen?|Schreib oder sag, was dir durch den Kopf geht.|Kopf frei bekommen|Hilf mir, morgen zu planen.|Gespräch starten|Im Chat ausprobieren|Alle Werkzeuge und Beispiele|Mein Tag|Aufgaben erledigen|Recherche|Meine Finanzen|Gesundheit|Unternehmen|Anmelden oder registrieren|Mit Google fortfahren|Per E-Mail fortfahren|Mit Telegram fortfahren|Schließen|Nachricht senden|Datei anhängen|Erzähl Velia, was du vorhast…|Mein Profil|Beispiel|Zurück zum Chat|Sprache konnte nicht gespeichert werden. Versuche es erneut.',
 es:'Idioma|¿En qué puedo ayudarte hoy?|Escribe o di lo que tienes en mente.|Libera espacio en tu mente|Ayúdame a planificar el día de mañana.|Empezar a hablar|Probar en el chat|Todas las herramientas y ejemplos|Mi día|Hacer una tarea|Investigación|Mis finanzas|Salud|Empresa|Iniciar sesión o registrarse|Continuar con Google|Continuar por correo|Continuar con Telegram|Cerrar|Enviar mensaje|Adjuntar un archivo|Cuéntale a Velia qué tienes en mente…|Mi perfil|Ejemplo|Volver al chat|No se pudo guardar el idioma. Inténtalo de nuevo.',
 fr:'Langue|Comment puis-je t’aider aujourd’hui ?|Écris ou dis ce que tu as en tête.|Libère-toi l’esprit|Aide-moi à organiser ma journée de demain.|Commencer à parler|Essayer dans le chat|Tous les outils et exemples|Ma journée|Accomplir une tâche|Recherche|Mes finances|Santé|Entreprise|Se connecter ou s’inscrire|Continuer avec Google|Continuer par e-mail|Continuer avec Telegram|Fermer|Envoyer le message|Joindre un fichier|Dis à Velia ce que tu as en tête…|Mon profil|Exemple|Retour au chat|Impossible d’enregistrer la langue. Réessaie.',
 hi:'भाषा|आज मैं आपकी क्या मदद करूँ?|जो मन में है, लिखें या बोलें।|सब कुछ याद रखने की ज़रूरत नहीं|कल की योजना बनाने में मेरी मदद करें।|बात शुरू करें|चैट में आज़माएँ|सभी टूल और उदाहरण|मेरा दिन|काम पूरा करें|शोध|मेरे वित्त|स्वास्थ्य|कंपनी|साइन इन करें या खाता बनाएँ|Google के साथ जारी रखें|ईमेल से जारी रखें|Telegram के साथ जारी रखें|बंद करें|संदेश भेजें|फ़ाइल जोड़ें|Velia को बताएँ कि आप क्या करना चाहते हैं…|मेरी प्रोफ़ाइल|उदाहरण|चैट पर लौटें|भाषा सहेजी नहीं जा सकी। फिर कोशिश करें।',
 id:'Bahasa|Apa yang bisa kubantu hari ini?|Tulis atau ucapkan apa yang ada di pikiranmu.|Tak perlu mengingat semuanya|Bantu aku merencanakan hari esok.|Mulai bicara|Coba di chat|Semua alat dan contoh|Hariku|Selesaikan tugas|Riset|Keuanganku|Kesehatan|Perusahaan|Masuk atau daftar|Lanjutkan dengan Google|Lanjutkan lewat email|Lanjutkan dengan Telegram|Tutup|Kirim pesan|Lampirkan file|Beri tahu Velia apa yang ingin kamu lakukan…|Profilku|Contoh|Kembali ke chat|Bahasa tidak dapat disimpan. Coba lagi.',
 it:'Lingua|Come posso aiutarti oggi?|Scrivi o di’ quello che hai in mente.|Libera la mente|Aiutami a organizzare la giornata di domani.|Inizia a parlare|Prova nella chat|Tutti gli strumenti e gli esempi|La mia giornata|Svolgi un’attività|Ricerca|Le mie finanze|Salute|Azienda|Accedi o registrati|Continua con Google|Continua via e-mail|Continua con Telegram|Chiudi|Invia messaggio|Allega un file|Racconta a Velia cosa hai in mente…|Il mio profilo|Esempio|Torna alla chat|Impossibile salvare la lingua. Riprova.',
 ja:'言語|今日は何をお手伝いしましょうか？|気になっていることを入力するか、話してみてください。|全部覚えておく必要はありません|明日の予定を立てるのを手伝って。|会話を始める|チャットで試す|すべてのツールと例|今日の予定|作業を進める|調査|家計・資産|健康|チーム・企業|ログインまたは登録|Google で続行|メールで続行|Telegram で続行|閉じる|メッセージを送信|ファイルを添付|やりたいことを Velia に伝える…|プロフィール|例|チャットに戻る|言語を保存できませんでした。もう一度お試しください。',
 ko:'언어|오늘 무엇을 도와드릴까요?|생각하고 있는 일을 쓰거나 말해 보세요.|모든 것을 기억할 필요는 없어요|내일 계획을 세우는 데 도와줘.|대화 시작|채팅에서 시도|모든 도구 및 예시|나의 하루|작업 수행|조사|내 재정|건강|회사|로그인 또는 가입|Google로 계속|이메일로 계속|Telegram으로 계속|닫기|메시지 보내기|파일 첨부|하고 싶은 일을 Velia에게 알려주세요…|내 프로필|예시|채팅으로 돌아가기|언어를 저장하지 못했습니다. 다시 시도하세요.',
 nl:'Taal|Waar kan ik je vandaag mee helpen?|Typ of zeg wat je bezighoudt.|Maak je hoofd leeg|Help me morgen te plannen.|Begin een gesprek|Probeer in de chat|Alle tools en voorbeelden|Mijn dag|Een taak uitvoeren|Onderzoek|Mijn financiën|Gezondheid|Bedrijf|Inloggen of registreren|Doorgaan met Google|Doorgaan via e-mail|Doorgaan met Telegram|Sluiten|Bericht sturen|Bestand toevoegen|Vertel Velia wat je wilt doen…|Mijn profiel|Voorbeeld|Terug naar de chat|Taal opslaan is mislukt. Probeer het opnieuw.',
 pl:'Język|W czym mogę dziś pomóc?|Napisz lub powiedz, co masz na myśli.|Zwolnij miejsce w głowie|Pomóż mi zaplanować jutrzejszy dzień.|Rozpocznij rozmowę|Wypróbuj na czacie|Wszystkie narzędzia i przykłady|Mój dzień|Wykonaj zadanie|Badania|Moje finanse|Zdrowie|Firma|Zaloguj się lub zarejestruj|Kontynuuj z Google|Kontynuuj przez e-mail|Kontynuuj z Telegramem|Zamknij|Wyślij wiadomość|Dołącz plik|Powiedz Velii, co chcesz zrobić…|Mój profil|Przykład|Wróć do czatu|Nie udało się zapisać języka. Spróbuj ponownie.',
 pt:'Idioma|Como posso ajudar hoje?|Escreve ou diz o que tens em mente.|Liberta espaço na tua cabeça|Ajuda-me a planear o dia de amanhã.|Começar a falar|Experimentar no chat|Todas as ferramentas e exemplos|O meu dia|Realizar uma tarefa|Pesquisa|As minhas finanças|Saúde|Empresa|Iniciar sessão ou registar-se|Continuar com Google|Continuar por e-mail|Continuar com Telegram|Fechar|Enviar mensagem|Anexar ficheiro|Diz à Velia o que tens em mente…|O meu perfil|Exemplo|Voltar ao chat|Não foi possível guardar o idioma. Tenta novamente.',
 tr:'Dil|Bugün nasıl yardımcı olabilirim?|Aklındakini yaz ya da söyle.|Her şeyi aklında tutma|Yarını planlamama yardım et.|Konuşmaya başla|Sohbette dene|Tüm araçlar ve örnekler|Günüm|İşleri hallet|Araştırma|Finansım|Sağlık|Şirket|Giriş yap veya kaydol|Google ile devam et|E-postayla devam et|Telegram ile devam et|Kapat|Mesaj gönder|Dosya ekle|Aklındakini Velia’ya anlat…|Profilim|Örnek|Sohbete dön|Dil kaydedilemedi. Tekrar dene.',
 uk:'Мова|Чим можу допомогти сьогодні?|Напиши або скажи, що в тебе на думці.|Не тримай усе в голові|Допоможи спланувати завтрашній день.|Почати розмову|Спробувати в чаті|Усі інструменти й приклади|Мій день|Виконати завдання|Дослідження|Мої фінанси|Здоров’я|Компанія|Увійти або зареєструватися|Продовжити з Google|Продовжити з поштою|Продовжити з Telegram|Закрити|Надіслати повідомлення|Додати файл|Розкажи Велії, що ти задумав…|Мій профіль|Приклад|До чату|Не вдалося зберегти мову. Спробуй ще раз.',
 vi:'Ngôn ngữ|Hôm nay tôi có thể giúp gì?|Hãy viết hoặc nói điều bạn đang nghĩ.|Không cần nhớ mọi thứ|Giúp tôi lên kế hoạch cho ngày mai.|Bắt đầu trò chuyện|Thử trong chat|Tất cả công cụ và ví dụ|Ngày của tôi|Hoàn thành công việc|Nghiên cứu|Tài chính của tôi|Sức khỏe|Công ty|Đăng nhập hoặc đăng ký|Tiếp tục với Google|Tiếp tục qua email|Tiếp tục với Telegram|Đóng|Gửi tin nhắn|Đính kèm tệp|Cho Velia biết bạn muốn làm gì…|Hồ sơ của tôi|Ví dụ|Quay lại chat|Không thể lưu ngôn ngữ. Hãy thử lại.',
 zh:'语言|今天有什么可以帮你？|输入或说出你正在想的事。|不用把所有事都记在脑子里|帮我规划明天的安排。|开始语音对话|在聊天中试用|所有工具和示例|我的一天|完成任务|研究|我的财务|健康|公司|登录或注册|使用 Google 继续|通过电子邮件继续|使用 Telegram 继续|关闭|发送消息|附加文件|告诉 Velia 你想做什么…|我的资料|示例|返回聊天|无法保存语言，请重试。',
};
const copy = Object.fromEntries(Object.entries(data).map(([code,row])=>[code,Object.fromEntries(row.split('|').map((part,i)=>[columns[i],part]))]));
export function normalizeLocale(value){
  if(typeof value!=='string'||!(/^[a-z]{2,3}(?:-[a-z0-9]{2,8}){0,4}$/i.test(value)))return null;
  const root=value.toLowerCase().split('-')[0];const code=root==='in'?'id':root;
  return Object.hasOwn(languages,code)?code:null;
}
export function chooseLocale(browser=[],manual=null){
  return normalizeLocale(manual)||Array.from(browser,normalizeLocale).find(Boolean)||'en';
}
const key='velia-site-language-v1';
export function guestLocale(){
  let manual;try{manual=localStorage.getItem(key);}catch{}
  return chooseLocale(navigator.languages?.length?navigator.languages:[navigator.language],manual);
}
let current='ru';
const original=new WeakMap();
export function uiText(name){return copy[current]?.[name]||copy.en[name]||'';}
export function uiLocale(){return current;}
const enMore={'it-studio':'IT Studio',agentix:'Agentix',autopilot:'Tasks and missions',shared:'Shared workspace',deepalpha:'DeepAlpha',workIncome:'Work and income',notes:'Notes',pulse:'Reminders',map:'Places and routes',memory:'Memory',balance:'Plans and credits',guardian:'Security',plugins:'Connections',voice:'Voice',tutor:'Study',agents:'AI assistants',studio:'Studio',projects:'Projects',nutrition:'Nutrition',workspace:'Workspace',knowledge:'Health and learning',creation:'AI and automation',personalGroup:'Personal',settings:'Settings'};
export function sectionLabel(id,original){
  if(current==='ru')return original;
  const name=({medical:'health',workbench:'work',work:'workIncome'})[id]||id;
  return uiText(name)||enMore[name]||original;
}
export function applyLocale(locale,{remember=false,device=false}={}){
  current=normalizeLocale(locale)||'en';
  if(remember){try{localStorage.setItem(key,current);}catch{}}
  if(device){
    // Host-only, no identifying data. Retained for same-site sign-in including OAuth redirects.
    try{document.cookie='velia_site_language='+current+'; Max-Age=31536000; Path=/; SameSite=Lax'+(location.protocol==='https:'?'; Secure':'');}catch{}
  }
  document.documentElement.lang=current;
  document.documentElement.dataset.siteLocale=current;
  document.title=current==='ru'?'VELIA — твой ИИ-ассистент':'VELIA';
  for(const el of document.querySelectorAll('[data-ui]')){
    const value=uiText(el.dataset.ui);
    if(value)el.textContent=value;
  }
  for(const [attribute,key] of [['placeholder','uiPlaceholder'],['aria-label','uiLabel']]){
    for(const el of document.querySelectorAll('[data-'+(attribute==='placeholder'?'ui-placeholder':'ui-label')+']'))el.setAttribute(attribute,uiText(el.dataset[key]));
  }
  for(const attr of ['data-en','data-en-placeholder']){
    for(const el of document.querySelectorAll('['+attr+']')){
      const label=attr==='data-en';
      if(!original.has(el))original.set(el,label?el.textContent:el.placeholder);
      const value=current==='ru'?original.get(el):el.getAttribute(attr);
      if(label){el.textContent=value;if(current==='ru')el.removeAttribute('lang');else el.lang='en';}
      else el.placeholder=value;
    }
  }
  for(const el of document.querySelectorAll('.home-personal,.welcome-copy,#welcome h1'))el.dir=current==='ar'?'rtl':'auto';
  const sample=document.querySelector('#home-personal-sample');
  if(sample)sample.textContent=current==='ru'?'«Напомни завтра в 10:00 позвонить мастеру»':current==='en'?'“Remind me tomorrow at 10:00 to call the repair shop.”':uiText('plan');
  for(const picker of document.querySelectorAll('[data-site-language]'))picker.value=current;
}
export function mountLocalePicker(select,onChange){
  select.replaceChildren(...Object.entries(languages).map(([code,name])=>{
    const opt=document.createElement('option');opt.value=code;opt.lang=code;opt.textContent=name;return opt;
  }));
  select.value=current;
  select.addEventListener('change',async()=>{
    const previous=current;select.disabled=true;
    try{await onChange(select.value);}finally{select.disabled=false;select.value=current||previous;}
  });
}
