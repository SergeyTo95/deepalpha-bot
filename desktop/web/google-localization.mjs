// Deterministic, receipt-only localization. No model calls, no execution,
// no remote translation services. Dynamic identifiers and URLs remain intact.
const locales=["tr","de","fr","es","pt","it","uk","zh","ja","ar"];
const rows={
  docsAppended:["Mevcut Google Docs belgesine metni ekledim ve kaydedilen içeriği doğruladım.","Ich habe den Text zum vorhandenen Google-Docs-Dokument hinzugefügt und den gespeicherten Inhalt geprüft.","J’ai ajouté le texte au document Google Docs existant et vérifié son contenu enregistré.","He añadido el texto al documento de Google Docs existente y verificado el contenido guardado.","Adicionei o texto ao documento existente do Google Docs e verifiquei o conteúdo salvo.","Ho aggiunto il testo al documento Google Docs esistente e verificato il contenuto salvato.","Я додала текст до наявного документа Google Docs і перевірила збережений вміст.","已向现有 Google 文档添加文本，并验证保存的内容。","既存の Google ドキュメントにテキストを追加し、保存された内容を確認しました。","أضفت النص إلى مستند Google Docs الحالي وتحققت من المحتوى المحفوظ."],
  docsCreated:["Google Docs belgesini oluşturdum ve içeriğini ekledim.","Ich habe das Google-Docs-Dokument erstellt und den Inhalt eingefügt.","J’ai créé le document Google Docs et ajouté son contenu.","He creado el documento de Google Docs y añadido su contenido.","Criei o documento no Google Docs e adicionei o conteúdo.","Ho creato il documento Google Docs e aggiunto il contenuto.","Я створила документ Google Docs і додала вміст.","已创建 Google 文档并添加内容。","Google ドキュメントを作成し、内容を追加しました。","أنشأت مستند Google Docs وأضفت محتواه."],
  sheetsCreated:["Google E-Tablolar dosyasını oluşturdum ve verileri ekledim.","Ich habe die Google-Tabelle erstellt und die Daten eingefügt.","J’ai créé la feuille Google Sheets et ajouté les données.","He creado la hoja de Google Sheets y añadido los datos.","Criei a planilha no Google Sheets e adicionei os dados.","Ho creato il foglio Google Sheets e aggiunto i dati.","Я створила таблицю Google Sheets і додала дані.","已创建 Google 表格并添加数据。","Google スプレッドシートを作成し、データを追加しました。","أنشأت جدول Google Sheets وأضفت البيانات."],
  openDoc:["Belgeyi aç","Dokument öffnen","Ouvrir le document","Abrir documento","Abrir documento","Apri documento","Відкрити документ","打开文档","ドキュメントを開く","فتح المستند"],
  openSheet:["E-tabloyu aç","Tabelle öffnen","Ouvrir la feuille","Abrir hoja de cálculo","Abrir planilha","Apri foglio di calcolo","Відкрити таблицю","打开表格","スプレッドシートを開く","فتح جدول البيانات"],
  uncertain:["Sonuç doğrulanmadı. Yeniden denemeden önce {service} hizmetindeki sonucu kontrol et; işlem gerçekleşmiş olabilir.","Das Ergebnis wurde nicht bestätigt. Prüfe vor einem erneuten Versuch das Ergebnis in {service}; die Aktion könnte bereits erfolgt sein.","Le résultat n’a pas été confirmé. Vérifie {service} avant de réessayer : l’action a peut-être déjà été effectuée.","No se ha confirmado el resultado. Comprueba {service} antes de volver a intentarlo: es posible que la acción ya se haya realizado.","O resultado não foi confirmado. Verifique {service} antes de tentar novamente: a ação pode já ter ocorrido.","Il risultato non è stato confermato. Controlla {service} prima di riprovare: l’azione potrebbe essere già avvenuta.","Результат не підтверджено. Перед повторною спробою перевір {service}: дія могла вже відбутися.","结果尚未确认。重试前请检查 {service}，操作可能已完成。","結果を確認できませんでした。操作が完了している可能性があるため、再試行の前に {service} を確認してください。","لم يتم تأكيد النتيجة. تحقق من {service} قبل إعادة المحاولة، فقد تكون العملية قد تمت بالفعل."],
  draftCreated:["Bağlı Gmail hesabında bir taslak oluşturdum. E-posta gönderilmedi.","Ich habe im verbundenen Gmail-Konto einen Entwurf erstellt. Die E-Mail wurde nicht gesendet.","J’ai créé un brouillon dans le compte Gmail connecté. Le message n’a pas été envoyé.","He creado un borrador en la cuenta de Gmail conectada. El correo no se ha enviado.","Criei um rascunho na conta do Gmail conectada. O e-mail não foi enviado.","Ho creato una bozza nell’account Gmail collegato. L’e-mail non è stata inviata.","Я створила чернетку в підключеному Gmail. Лист не надіслано.","已在关联的 Gmail 帐号中创建草稿。邮件尚未发送。","接続済みの Gmail アカウントに下書きを作成しました。メールは送信していません。","أنشأت مسودة في حساب Gmail المتصل. لم يتم إرسال الرسالة."],
  sent:["Gmail, “{subject}” taslağının {to} adresine gönderildiğini doğruladı.","Gmail hat bestätigt, dass der Entwurf „{subject}“ an {to} gesendet wurde.","Gmail a confirmé l’envoi du brouillon « {subject} » à {to}.","Gmail confirmó que el borrador «{subject}» se envió a {to}.","O Gmail confirmou o envio do rascunho «{subject}» para {to}.","Gmail ha confermato l’invio della bozza «{subject}» a {to}.","Gmail підтвердив надсилання чернетки «{subject}» на {to}.","Gmail 已确认草稿“{subject}”已发送至 {to}。","Gmail が下書き「{subject}」を {to} に送信したことを確認しました。","أكد Gmail إرسال المسودة «{subject}» إلى {to}."],
  sendConfirm:["Bu mevcut Gmail taslağı gönderilsin mi?","Diesen vorhandenen Gmail-Entwurf senden?","Envoyer ce brouillon Gmail existant ?","¿Enviar este borrador de Gmail?","Enviar este rascunho do Gmail?","Inviare questa bozza Gmail esistente?","Надіслати цю чернетку Gmail?","发送此现有 Gmail 草稿？","この Gmail の下書きを送信しますか？","هل تريد إرسال مسودة Gmail الحالية؟"],
  to:["Alıcı: ","An: ","À : ","Para: ","Para: ","A: ","Кому: ","收件人：","宛先：","إلى: "],
  sendCancelled:["Gönderme iptal edildi. Hiçbir şey gönderilmedi.","Versand abgebrochen. Es wurde nichts gesendet.","Envoi annulé. Rien n’a été envoyé.","Envío cancelado. No se ha enviado nada.","Envio cancelado. Nada foi enviado.","Invio annullato. Non è stato inviato nulla.","Надсилання скасовано. Нічого не надіслано.","发送已取消。未发送任何邮件。","送信をキャンセルしました。何も送信していません。","تم إلغاء الإرسال. لم يتم إرسال أي شيء."],
  sendUnavailable:["E-posta gönderilmedi. Mevcut bir taslağı yalnızca kendi bağlı Gmail adresine göndermek için konusunu tırnak içinde belirt. Diğer gönderme işlemleri henüz desteklenmiyor.","Es wurde keine E-Mail gesendet. Gib den genauen Betreff in Anführungszeichen an, um einen bestehenden Entwurf an deine eigene verbundene Gmail-Adresse zu senden. Andere Versandarten werden noch nicht unterstützt.","Aucun e-mail n’a été envoyé. Pour envoyer un brouillon existant à ta propre adresse Gmail connectée, indique son objet exact entre guillemets. Les autres envois ne sont pas encore pris en charge.","No se ha enviado ningún correo. Para enviar un borrador existente a tu propia dirección de Gmail conectada, indica el asunto exacto entre comillas. Otros tipos de envío aún no están disponibles.","Nenhum e-mail foi enviado. Para enviar um rascunho existente ao seu próprio Gmail conectado, indique o assunto exato entre aspas. Outros envios ainda não são compatíveis.","Nessuna e-mail è stata inviata. Per inviare una bozza esistente al tuo indirizzo Gmail collegato, indica l’oggetto esatto tra virgolette. Gli altri invii non sono ancora supportati.","Лист не надіслано. Щоб надіслати наявну чернетку на власну підключену адресу Gmail, вкажи точну тему в лапках. Інші сценарії надсилання поки не підтримуються.","未发送邮件。若要将现有草稿发送到自己的关联 Gmail 地址，请用引号注明准确主题。暂不支持其他发送方式。","メールは送信していません。既存の下書きを自分の接続済み Gmail アドレスに送るには、正確な件名を引用符で指定してください。他の送信方法にはまだ対応していません。","لم يتم إرسال أي بريد. لإرسال مسودة موجودة إلى عنوان Gmail المتصل الخاص بك، حدد موضوعها بالضبط بين علامتي اقتباس. طرق الإرسال الأخرى غير مدعومة بعد."],
  sendUnknown:["Gmail gönderimi doğrulamadı. Yeniden denemeden önce Gönderilenler klasörünü kontrol et.","Gmail hat den Versand nicht bestätigt. Prüfe vor einem erneuten Versuch den Ordner „Gesendet“.","Gmail n’a pas confirmé l’envoi. Vérifie le dossier Messages envoyés avant de réessayer.","Gmail no ha confirmado el envío. Revisa Enviados antes de volver a intentarlo.","O Gmail não confirmou o envio. Verifique Enviados antes de tentar novamente.","Gmail non ha confermato l’invio. Controlla Posta inviata prima di riprovare.","Gmail не підтвердив надсилання. Перед повторною спробою перевір папку «Надіслані».","Gmail 尚未确认发送。重试前请检查已发送邮件。","Gmail が送信を確認できませんでした。再試行する前に送信済みフォルダを確認してください。","لم يؤكد Gmail الإرسال. تحقق من مجلد الرسائل المرسلة قبل إعادة المحاولة."],
  noDraft:["Bu konuya ve yalnızca kendi adresine sahip tek bir taslak bulunamadı. Hiçbir şey gönderilmedi.","Es wurde kein eindeutiger Entwurf mit diesem Betreff und deiner Adresse als einzigem Empfänger gefunden. Nichts wurde gesendet.","Aucun brouillon unique avec cet objet et ta seule adresse comme destinataire n’a été trouvé. Rien n’a été envoyé.","No se encontró un borrador único con ese asunto y tu dirección como único destinatario. No se envió nada.","Não foi encontrado um rascunho único com esse assunto e seu endereço como único destinatário. Nada foi enviado.","Non è stata trovata una bozza univoca con questo oggetto e il tuo indirizzo come unico destinatario. Nulla è stato inviato.","Не знайдено єдиної чернетки з цією темою та твоєю адресою як єдиним отримувачем. Нічого не надіслано.","未找到主题完全匹配且唯一收件人为你自己的草稿。未发送任何邮件。","件名が一致し、自分のアドレスだけが宛先の下書きを一意に特定できませんでした。送信していません。","لم يتم العثور على مسودة فريدة بهذا الموضوع وعنوانك كمستلم وحيد. لم يتم إرسال أي شيء."],
  draftCheckFailed:["Gmail taslağı doğrulayamadı. Hiçbir şey gönderilmedi.","Gmail konnte den Entwurf nicht verifizieren. Nichts wurde gesendet.","Gmail n’a pas pu vérifier le brouillon. Rien n’a été envoyé.","Gmail no pudo verificar el borrador. No se envió nada.","O Gmail não conseguiu verificar o rascunho. Nada foi enviado.","Gmail non ha potuto verificare la bozza. Nulla è stato inviato.","Gmail не зміг перевірити чернетку. Нічого не надіслано.","Gmail 无法验证草稿。未发送任何邮件。","Gmail で下書きを確認できませんでした。送信していません。","تعذر على Gmail التحقق من المسودة. لم يتم إرسال أي شيء."],
  calendarCreated:["Google Takvim'de etkinliği oluşturdum.","Ich habe den Termin in Google Kalender erstellt.","J’ai créé l’événement dans Google Agenda.","He creado el evento en Google Calendar.","Criei o evento no Google Agenda.","Ho creato l’evento in Google Calendar.","Я створила подію в Google Календарі.","已在 Google 日历中创建活动。","Google カレンダーに予定を作成しました。","أنشأت الحدث في تقويم Google."],
  calendarConfirm:["Google Takvim'de etkinlik oluşturulsun mu?","Termin in Google Kalender erstellen?","Créer un événement dans Google Agenda ?","¿Crear el evento en Google Calendar?","Criar evento no Google Agenda?","Creare l’evento in Google Calendar?","Створити подію в Google Календарі?","在 Google 日历中创建活动？","Google カレンダーに予定を作成しますか？","هل تريد إنشاء الحدث في تقويم Google؟"],
  start:["Başlangıç: ","Beginn: ","Début : ","Inicio: ","Início: ","Inizio: ","Початок: ","开始：","開始：","البداية: "],
  end:["Bitiş: ","Ende: ","Fin : ","Fin: ","Fim: ","Fine: ","Кінець: ","结束：","終了：","النهاية: "],
  location:["Konum: ","Ort: ","Lieu : ","Ubicación: ","Local: ","Luogo: ","Місце: ","地点：","場所：","الموقع: "],
  calendar:["Takvim: ","Kalender: ","Agenda : ","Calendario: ","Agenda: ","Calendario: ","Календар: ","日历：","カレンダー：","التقويم: "],
  calendarAccount:["Etkinlik açılmıyorsa Google Takvim'de aynı hesabın seçili olduğunu kontrol et.","Wenn der Termin nicht geöffnet werden kann, prüfe, ob Google Kalender dasselbe Konto verwendet.","Si l’événement ne s’ouvre pas, vérifie que Google Agenda utilise le même compte.","Si el evento no se abre, comprueba que Google Calendar utiliza la misma cuenta.","Se o evento não abrir, verifique se o Google Agenda usa a mesma conta.","Se l’evento non si apre, verifica che Google Calendar utilizzi lo stesso account.","Якщо подія не відкривається, перевір, чи в Google Календарі вибрано той самий акаунт.","若无法打开活动，请确认 Google 日历使用的是同一帐号。","予定を開けない場合は、Google カレンダーで同じアカウントを使用しているか確認してください。","إذا لم يفتح الحدث، تحقق من استخدام الحساب نفسه في تقويم Google."],
  openEvent:["Google Takvim'de aç","In Google Kalender öffnen","Ouvrir dans Google Agenda","Abrir en Google Calendar","Abrir no Google Agenda","Apri in Google Calendar","Відкрити в Google Календарі","在 Google 日历中打开","Google カレンダーで開く","فتح في تقويم Google"],
  cancelled:["İşlem iptal edildi. Google'da değişiklik yapılmadı.","Aktion abgebrochen. In Google wurde nichts geändert.","Action annulée. Aucun changement n’a été effectué dans Google.","Acción cancelada. No se ha modificado nada en Google.","Ação cancelada. Nada foi alterado no Google.","Azione annullata. Nessuna modifica in Google.","Дію скасовано. У Google нічого не змінено.","操作已取消。未对 Google 进行更改。","操作をキャンセルしました。Google には何も変更を加えていません。","تم إلغاء العملية. لم يتم تغيير أي شيء في Google."],
  signIn:["Devam etmek için VELIA'ya giriş yap.","Melde dich bei VELIA an, um fortzufahren.","Connecte-toi à VELIA pour continuer.","Inicia sesión en VELIA para continuar.","Entre na VELIA para continuar.","Accedi a VELIA per continuare.","Увійди у VELIA, щоб продовжити.","请登录 VELIA 以继续。","続行するには VELIA にログインしてください。","سجّل الدخول إلى VELIA للمتابعة."],
  connect:["Ayarlar > Bağlantılar bölümünden Google hesabını bağla.","Verbinde dein Google-Konto unter Einstellungen > Verbindungen.","Connecte Google dans Paramètres > Connexions.","Conecta Google en Ajustes > Conexiones.","Conecte o Google em Configurações > Conexões.","Collega Google in Impostazioni > Connessioni.","Підключи Google у налаштуваннях підключень.","请在设置 > 连接中关联 Google。","設定 > 接続で Google を接続してください。","اربط Google من الإعدادات > الاتصالات."],
  denied:["Erişim reddedildi. Google hesabını yeniden bağla ve gerekli izinleri ver.","Zugriff verweigert. Verbinde Google erneut und erteile die erforderlichen Berechtigungen.","Accès refusé. Reconnecte Google et accorde les autorisations requises.","Acceso denegado. Vuelve a conectar Google y concede los permisos necesarios.","Acesso negado. Reconecte o Google e conceda as permissões necessárias.","Accesso negato. Ricollega Google e concedi le autorizzazioni necessarie.","Доступ відхилено. Підключи Google повторно та надай необхідні дозволи.","访问被拒绝。请重新连接 Google 并授予必要权限。","アクセスが拒否されました。Google を再接続し、必要な権限を許可してください。","تم رفض الوصول. أعد ربط Google وامنح الأذونات اللازمة."],
  apiDisabled:["{service} API, VELIA projesinde etkin değil. VELIA desteğiyle iletişime geç.","Die {service}-API ist im VELIA-Projekt nicht aktiviert. Kontaktiere den VELIA-Support.","L’API {service} n’est pas activée dans le projet VELIA. Contacte l’assistance VELIA.","La API de {service} no está habilitada en el proyecto VELIA. Contacta con el soporte de VELIA.","A API do {service} não está ativada no projeto VELIA. Contate o suporte da VELIA.","L’API {service} non è abilitata nel progetto VELIA. Contatta l’assistenza VELIA.","API {service} не ввімкнено в проєкті VELIA. Звернися до підтримки VELIA.","VELIA 项目尚未启用 {service} API。请联系 VELIA 支持。","VELIA プロジェクトで {service} API が有効になっていません。VELIA サポートに連絡してください。","واجهة API لخدمة {service} غير مفعلة في مشروع VELIA. تواصل مع دعم VELIA."],
  permissions:["{service} için gerekli izinler verilmedi. Google hesabını yeniden bağla ve izin ver.","Die erforderlichen Berechtigungen für {service} fehlen. Verbinde Google erneut und erteile den Zugriff.","Les autorisations nécessaires pour {service} manquent. Reconnecte Google et accorde l’accès.","Faltan los permisos necesarios para {service}. Vuelve a conectar Google y concede acceso.","Faltam permissões para {service}. Reconecte o Google e conceda acesso.","Mancano le autorizzazioni per {service}. Ricollega Google e concedi l’accesso.","Немає необхідних дозволів для {service}. Підключи Google повторно та надай доступ.","缺少 {service} 所需权限。请重新连接 Google 并授权。","{service} に必要な権限がありません。Google を再接続してアクセスを許可してください。","الأذونات اللازمة لخدمة {service} غير متاحة. أعد ربط Google وامنح حق الوصول."],
  rate:["{service} istekleri geçici olarak sınırladı. Daha sonra tekrar dene.","{service} hat Anfragen vorübergehend begrenzt. Versuche es später erneut.","{service} limite temporairement les requêtes. Réessaie plus tard.","{service} ha limitado temporalmente las solicitudes. Inténtalo más tarde.","{service} limitou temporariamente as solicitações. Tente novamente mais tarde.","{service} ha limitato temporaneamente le richieste. Riprova più tardi.","{service} тимчасово обмежив запити. Спробуй пізніше.","{service} 暂时限制请求，请稍后重试。","{service} がリクエストを一時的に制限しています。後で再試行してください。","فرضت خدمة {service} قيودًا مؤقتة على الطلبات. حاول لاحقًا."],
  notFound:["{service} istenen öğeyi bulamadı. Var olduğunu ve erişilebilir olduğunu kontrol et.","{service} konnte das gewünschte Element nicht finden. Prüfe, ob es existiert und zugänglich ist.","{service} n’a pas trouvé l’élément demandé. Vérifie qu’il existe et qu’il est accessible.","{service} no encontró el elemento solicitado. Comprueba que existe y es accesible.","{service} não encontrou o item solicitado. Verifique se existe e está acessível.","{service} non ha trovato l’elemento richiesto. Verifica che esista e sia accessibile.","{service} не знайшов потрібний об'єкт. Перевір, чи він існує та доступний.","{service} 未找到所请求的项目。请确认其存在且可访问。","{service} で対象が見つかりませんでした。存在とアクセス権を確認してください。","لم تعثر خدمة {service} على العنصر المطلوب. تحقق من وجوده وإمكانية الوصول إليه."],
  invalid:["İşlem parametreleri geçersiz. İsteğini netleştir ve tekrar dene.","Die Aktionsparameter sind ungültig. Präzisiere die Anfrage und versuche es erneut.","Les paramètres de l’action sont invalides. Précise la demande et réessaie.","Los parámetros de la acción no son válidos. Aclara la solicitud y vuelve a intentarlo.","Os parâmetros da ação são inválidos. Esclareça o pedido e tente novamente.","I parametri dell’azione non sono validi. Chiarisci la richiesta e riprova.","Параметри дії некоректні. Уточни запит і повтори спробу.","操作参数无效。请明确请求后重试。","操作パラメータが無効です。リクエストを明確にして再試行してください。","معلمات العملية غير صالحة. وضّح الطلب وحاول مجددًا."],
  busy:["Başka bir işlem sürüyor. Biraz sonra tekrar dene.","Eine andere Aktion läuft noch. Versuche es gleich noch einmal.","Une autre action est en cours. Réessaie dans un instant.","Hay otra acción en curso. Inténtalo de nuevo en breve.","Outra ação está em andamento. Tente novamente em instantes.","Un’altra azione è in corso. Riprova tra poco.","Триває інша дія. Спробуй трохи пізніше.","另一项操作正在进行，请稍后重试。","別の操作が進行中です。少し待ってから再試行してください。","هناك عملية أخرى قيد التنفيذ. حاول مجددًا بعد قليل."],
  attempted:["Bu işlem daha önce denendi. ","Diese Aktion wurde bereits versucht. ","Cette action a déjà été tentée. ","Esta acción ya se ha intentado. ","Esta ação já foi tentada. ","Questa azione è già stata tentata. ","Цю дію вже намагалися виконати. ","此操作已尝试过。","この操作は既に試行されています。","تمت محاولة هذه العملية سابقًا. "],
  connectionChanged:["Bağlantı değişti. İsteği yeni bir mesajda gönder.","Die Verbindung hat sich geändert. Sende die Anfrage als neue Nachricht.","La connexion a changé. Envoie la demande dans un nouveau message.","La conexión ha cambiado. Envía la solicitud en un mensaje nuevo.","A conexão mudou. Envie o pedido em uma nova mensagem.","La connessione è cambiata. Invia la richiesta in un nuovo messaggio.","Підключення змінилося. Надішли запит новим повідомленням.","连接已更改，请通过新消息提交请求。","接続が変更されました。新しいメッセージでリクエストしてください。","تغير الاتصال. أرسل الطلب في رسالة جديدة."],
  toolUnavailable:["Bu araç bağlı hesapta kullanılamıyor.","Dieses Werkzeug ist im verbundenen Konto nicht verfügbar.","Cet outil n’est pas disponible dans le compte connecté.","Esta herramienta no está disponible en la cuenta conectada.","Esta ferramenta não está disponível na conta conectada.","Questo strumento non è disponibile nell’account collegato.","Цей інструмент недоступний у підключеному акаунті.","关联帐号无法使用此工具。","接続済みアカウントでこのツールは利用できません。","هذه الأداة غير متاحة في الحساب المتصل."],
  clarify:["İsteği tamamlayamadım. Ayrıntıları netleştir ve tekrar dene.","Ich konnte die Anfrage nicht abschließen. Präzisiere die Angaben und versuche es erneut.","Je n’ai pas pu terminer la demande. Précise les détails et réessaie.","No pude completar la solicitud. Aclara los detalles y vuelve a intentarlo.","Não consegui concluir o pedido. Esclareça os detalhes e tente novamente.","Non ho potuto completare la richiesta. Chiarisci i dettagli e riprova.","Не вдалося завершити запит. Уточни деталі та спробуй ще раз.","未能完成请求。请明确细节后重试。","リクエストを完了できませんでした。詳細を明確にして再試行してください。","لم أتمكن من إكمال الطلب. وضّح التفاصيل وحاول مجددًا."],
  context:["İstek çok büyük. Birkaç adıma böl.","Die Anfrage ist zu umfangreich. Teile sie in mehrere Schritte auf.","La demande est trop volumineuse. Divise-la en plusieurs étapes.","La solicitud es demasiado extensa. Divídela en varios pasos.","O pedido é muito grande. Divida-o em várias etapas.","La richiesta è troppo ampia. Dividila in più passaggi.","Запит завеликий. Розділи його на кілька кроків.","请求过大，请分成多个步骤。","リクエストが大きすぎます。複数の手順に分けてください。","الطلب كبير جدًا. قسّمه إلى عدة خطوات."],
  explicit:["Bu değişikliği yapmamı açıkça istemen gerekiyor.","Für diese Änderung ist eine ausdrückliche Anfrage erforderlich.","Une demande explicite est nécessaire pour effectuer cette modification.","Se requiere una solicitud explícita para realizar este cambio.","É necessário um pedido explícito para realizar esta alteração.","Per questa modifica è necessaria una richiesta esplicita.","Для цієї зміни потрібен явний запит.","进行此更改需要明确的请求。","この変更には明示的な依頼が必要です。","يلزم طلب صريح لإجراء هذا التغيير."],
  personalVerified:["{service}: değişiklik Google API tarafından doğrulandı.","{service}: Die Änderung wurde von der Google-API bestätigt.","{service} : la modification a été confirmée par l’API Google.","{service}: la API de Google confirmó el cambio.","{service}: a API do Google confirmou a alteração.","{service}: la modifica è stata confermata dall’API Google.","{service}: зміну підтверджено Google API.","{service}：Google API 已确认更改。","{service}：Google API が変更を確認しました。","{service}: أكدت واجهة Google API التغيير."],
  completed:[" (tamamlandı)"," (erledigt)"," (terminé)"," (completada)"," (concluída)"," (completata)"," (виконано)","（已完成）","（完了）"," (مكتملة)"],
  progress:["{service} ile çalışıyorum…","Ich arbeite mit {service}…","Je travaille avec {service}…","Estoy trabajando con {service}…","Estou trabalhando com {service}…","Sto lavorando con {service}…","Працюю з {service}…","正在处理 {service}…","{service} で処理中…","أعمل مع {service}…"],
};
function fmt(lang,key,vars={}){
  const i=locales.indexOf(lang),value=rows[key]?.[i];
  if(!value)return null;
  return value.replace(/\{(service|subject|to)\}/g,(whole,key)=>Object.hasOwn(vars,key)?String(vars[key]):whole);
}
const explicit={
  ru:"russian|русском|русский",en:"english|английском|английский",
  tr:"turkish|турецком|турецкий|türkçe",de:"german|немецком|немецкий|deutsch",
  fr:"french|французском|французский|français",es:"spanish|испанском|испанский|español",
  pt:"portuguese|португальском|португальский|português",it:"italian|итальянском|итальянский|italiano",
  uk:"ukrainian|украинском|українською|украинский",zh:"chinese|китайском|китайский|中文",
  ja:"japanese|японском|японский|日本語",ar:"arabic|арабском|арабский|العربية"
};
const signals={
  tr:/\b(?:oluştur|oluşturun|göster|gönder|belge|belgesi|metin|metni|bağlantı|lütfen|yaz|yazın|takvim|hesabım|dosya|aç|kontrol|benim|adresime)\b/giu,
  de:/\b(?:erstelle|erstellen|bitte|zeige|zeigen|sende|schicke|entwurf|dokument|einen|eine|meine|meinen|meinem|mit|inhalt|öffne|prüfe|kalender|datei)\b/giu,
  fr:/\b(?:crée|créer|créez|affiche|montre|envoyer|envoie|brouillon|avec|dans|mes|mon|une|le|les|document|contenu|lien|vérifie|fichier|agenda|donne)\b/giu,
  es:/\b(?:crea|crear|muéstrame|muestra|envía|enviar|borrador|con|mis|mi|los|las|una|documento|contenido|enlace|calendario|archivo|revisa|proporciona)\b/giu,
  pt:/\b(?:crie|criar|mostre|envie|enviar|rascunho|com|meus|minha|meu|uma|conteúdo|documento|link|planilha|calendário|arquivo|verifique|forneça)\b/giu,
  it:/\b(?:crea|creare|mostra|mostrami|invia|inviare|bozza|con|mio|mia|miei|una|documento|contenuto|collegamento|calendario|file|controlla|fornisci)\b/giu,
  en:/\b(?:create|show|send|draft|check|read|write|open|please|document|named|with|the|my|email|provide|link|calendar|file|content|text)\b/giu
};
export function detectGoogleReplyLanguage(input){
  const value=String(input||"").replace(/["«“][^"»”]*["»”]/gu," ").replace(/https?:\/\/\S+|[\w.+-]+@[\w.-]+\.[a-z]{2,}/giu," ").trim();
  if(!value)return "ru"; // legacy UI callers without a conversation
  for(const [lang,names] of Object.entries(explicit)){
    if(new RegExp("(?:answer|reply|respond|translate)\\s+(?:in|into|to)\\s+(?:"+names+")|(?:ответь|отвечай|переведи)\\s+на\\s+(?:"+names+")","iu").test(value))return lang;
  }
  if(/[\u3040-\u30ff]/u.test(value))return "ja";
  if(/[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff]/u.test(value))return "ar";
  if(/[\u3400-\u9fff]/u.test(value))return "zh";
  if(/[іїєґ]/iu.test(value)||/(?:^|[^\p{L}])(?:створи|надішли|перевір|чернетку|будь ласка)(?=$|[^\p{L}])/iu.test(value))return "uk";
  const cyr=(value.match(/\p{Script=Cyrillic}/gu)||[]).length,latin=(value.match(/\p{Script=Latin}/gu)||[]).length;
  if(cyr&&cyr>=latin/2)return "ru";
  // Unicode word tokenization avoids JS ASCII word-boundary failures for accents.
  const words=value.toLowerCase().match(/\p{L}+/gu)||[];
  const scored=Object.entries(signals).map(([lang,re])=>{
    const whole=new RegExp("^(?:"+re.source.replace(/^\\b|\\b$/g,"")+")$","iu");
    return [lang,words.filter(w=>whole.test(w)).length];
  }).sort((a,b)=>b[1]-a[1]);
  return scored[0]?.[1]>0&&scored[0][1]>(scored[1]?.[1]||0)?scored[0][0]:"en";
}
const direct={
  "I created the Google Docs document and added its content.":"docsCreated",
  "I created the Google Sheets spreadsheet and added the data.":"sheetsCreated",
  "I added the text to the existing Google Docs document and verified the saved content.":"docsAppended",
  "Open document":"openDoc","Open spreadsheet":"openSheet",
  "I created a draft in the connected Gmail account. The email has not been sent.":"draftCreated",
  "Send this existing Gmail draft?":"sendConfirm","To: ":"to",
  "Sending cancelled. Nothing was sent.":"sendCancelled",
  "I have not sent any email. To send an existing draft to your own connected Gmail address, specify its exact subject in quotes. Other sending requests are not supported yet.":"sendUnavailable",
  "Gmail did not confirm sending. Check Sent before trying again.":"sendUnknown",
  "Gmail did not confirm sending. Check Sent before trying again; do not create a duplicate.":"sendUnknown",
  "No unique draft with that exact subject and your own address as the only recipient was found. Nothing was sent.":"noDraft",
  "Gmail could not verify the draft. Nothing was sent.":"draftCheckFailed",
  "I created the event in Google Calendar.":"calendarCreated",
  "Create event in Google Calendar?":"calendarConfirm",
  "Start: ":"start","End: ":"end","Location: ":"location","Calendar: ":"calendar",
  "If the event does not open, check that Google Calendar is using the same account.":"calendarAccount",
  "Open event in Google Calendar":"openEvent",
  "Event creation was cancelled. Nothing was added to the calendar.":"cancelled",
  "The action was cancelled. Nothing was changed in Google.":"cancelled",
  "Sign in to VELIA to continue.":"signIn",
  "Connect Google in Settings > Connections.":"connect",
  "Access was denied. Reconnect Google and grant the required permissions.":"denied",
  "The action requires valid parameters. Clarify the request and try again.":"invalid",
  "Another action is still running. Try again shortly.":"busy",
  "This request was already attempted. ":"attempted",
  "The connection changed. Submit the request in a new message.":"connectionChanged",
  "This tool is not available in the connected account.":"toolUnavailable",
  "The tool description is too large. Clarify your request.":"clarify",
  "The context is too large. Split your request into several steps.":"context",
  "To add a meeting, explicitly ask to create a calendar event.":"explicit",
  "An explicit request is required to change tasks or contacts.":"explicit",
  " (completed)":"completed"
};
export function localizeGoogleText(lang,en){
  if(!locales.includes(lang))return en;
  const exact=Object.hasOwn(direct,en)?fmt(lang,direct[en]):null;
  if(exact)return exact;
  let m=en.match(/^(I created the Google (?:Docs document|Sheets spreadsheet) and added (?:its content|the data)\.)\n\n\[(Open (?:document|spreadsheet))\]\((https:\/\/docs\.google\.com\/(?:document|spreadsheets)\/d\/[A-Za-z0-9_-]+\/edit)\)$/u);
  if(m)return localizeGoogleText(lang,m[1])+"\n\n["+localizeGoogleText(lang,m[2])+"]("+m[3]+")";
  m=en.match(/^Gmail confirmed that the draft "([\s\S]+)" was sent to ([^\s]+)\.$/u);
  if(m)return fmt(lang,"sent",{subject:m[1],to:m[2]});
  m=en.match(/^(.+?) API is not enabled in the VELIA project\./u);
  if(m)return fmt(lang,"apiDisabled",{service:m[1]});
  m=en.match(/^Google has not granted the required permissions for (.+?)\./u);
  if(m)return fmt(lang,"permissions",{service:m[1]});
  m=en.match(/^(.+?) has temporarily limited requests\./u);
  if(m)return fmt(lang,"rate",{service:m[1]});
  m=en.match(/^(.+?) could not find the requested item\./u);
  if(m)return fmt(lang,"notFound",{service:m[1]});
  if(/rejected the action parameters|event date or time is invalid|time zone|event dates|duration must not exceed/i.test(en))return fmt(lang,"invalid");
  if(/not confirm|not confirmed|interrupted|unavailable or rejected|already attempted|already been used|check the corresponding service/i.test(en)){
    const service=en.match(/Google (?:Docs|Sheets|Calendar|Tasks|Contacts|Drive)|Gmail/)?.[0]||"Google";
    return fmt(lang,"uncertain",{service});
  }
  if(/^Sending is unavailable in this connection\. Nothing was sent\.$/.test(en))return fmt(lang,"sendUnavailable");
  if(/^This connection is still being configured/.test(en))return fmt(lang,"toolUnavailable");
  if(/^Google (?:Tasks|Contacts): change confirmed by Google API\.$/.test(en))return fmt(lang,"personalVerified",{service:en.split(":")[0]});
  m=en.match(/^Working with (.+)…$/u);if(m)return fmt(lang,"progress",{service:m[1]});
  return en; // unsupported phrases/ambiguous languages use the English fallback
}
