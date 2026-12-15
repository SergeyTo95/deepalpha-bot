# Velia Agent: voice browser entry

Opening the signed-in Velia Agent from the web header requests the existing microphone path immediately. A recognized utterance is a local preview, never a browser job. Leaving, hiding the tab, Escape, or Stop clears the session, releases capture, cancels pending public lookup, and suppresses late outputs. Search uses the existing configured public search backend (no model call); result links stay on screen and the existing Velvet synth reads the first two titles.

The explicit next option stages the exact utterance into the existing Browser Agent composer without sending. This first release does not promise step-level approval or rollback from the live browser engine. In particular the current agent run is detached from browser HTTP polling and its actions are not restricted to read-only primitives. Do not wire voice transcripts to that endpoint automatically until a server-side approval and cancellation boundary is qualified. No Freefall component or external dependency is included.

QA: sign in on a test account; click Velia Agent and grant microphone access if requested; dictate a harmless public lookup; check review, links and audio; repeat and Stop before the search resolves; check browser handoff only fills the draft and the normal microphone still works. Use a real Android browser before a rollout.

## Page Explain
The voice panel's “Что это значит?” opens a separate review dialog and closes the microphone. Where tab capture is supported, the chooser is explicit, only a confirmed browser track is accepted, audio is rejected, and capture stops as soon as one local frame has been copied. Select the crop and press “Объяснить”; only that crop is attached. For mobile browsers without tab capture, paste selected text or choose a screenshot and crop it. The result uses the existing Flash conversation pipeline in no-search/no-missions mode. It never runs Browser Agent or site actions, and saves the answer in the account's “Разбор страницы” chat. No new service.

## Compare pages and explain forms
“Сравнить страницы” takes two independent sources (A and B): selected text, a cropped screenshot, or both. On desktop each tab is selected independently. On Android use the paste/file path if tab capture is unavailable. Optional public source links are sanitized, stripped of query and fragment, and rendered separately after the answer; they are not fetched or sent for inference. Both sources must be ready before a single Flash completion. The same comparison may attach up to two JPEG crops, with A/B file names for reference.

“Помочь с формой” interprets field labels, formats, required marks, buttons and consents from a blank form. The user must confirm the selected fragment has no private data; selection edits clear that confirmation. This is guidance only, not autofill, and it cannot click or submit anything. Both modes make the existing no-search/no-missions conversation call and save results in separate, titled chats. No new dependency, worker, paid API or browser permission.

## Share from Android
On a browser that supports Web Share Target, install the web app from the production domain before using Android's Share chooser. No native Android binary is included in this change. The installed web app receives text/link or one PNG/JPEG/WebP (up to 10 MB). Active service worker handling stages a one-time, account-bound share locally for five minutes. Without an active worker the server redirects without parsing or storing the request. No page is fetched and no share content goes to a model before the review flow. A URL can be staged in the ordinary Flash composer; selected text/images can enter Explain, Compare (source A), or Form guidance. For a voice question select “Спросить голосом”; normal microphone permissions apply.

## Resume on another device
In Velia Agent, after a voice draft or lookup, use “Сохранить для другого устройства”. Review the editable goal, findings, next step and excluded options. Exactly one explicitly saved card per account is retained in the existing database, encrypted and owner-scoped. “Продолжить с того места” opens that card on another signed-in device. Continuing creates a text draft in the chat; no job runs until the user sends it. Removing the card does not delete chat history. No site monitor, background poll, new model or paid infrastructure is part of the change.

Release QA: install or refresh the installed web app in Android Chrome; share a harmless link and then a synthetic PNG from Gallery. Verify local review, paste/crop, no automatic messaging, and different-account denial. Save from the Agent on the phone, open the same card on desktop, verify the three editable context fields, and ensure “Продолжить в чате” fills only a draft. Test the actual PostgreSQL-backed gateway and one real Android share before calling this deployed.

## Show me where it says that
After Explain, Compare, or Form guidance, “Покажи, где написано” checks a short model-proposed quote against the selected source. Pasted text uses an exact unique match (ignoring whitespace and canonical Unicode variants), with the amount and punctuation preserved. For an image, the button runs a lazy, version-pinned Tesseract worker locally on the **same cropped JPEG** that was included in the original question. Only a unique, exact match among sufficiently confident words yields a marker, positioned from OCR coordinates rather than model coordinates. The highlighted region is approximate; the user can inspect the actual pixels. Ambiguous, unreadable, or absent matches never get a guessed box.

The image matcher supports Russian, English, and Turkish; choose the screenshot language if the default is wrong. The first use downloads the selected language data and one WASM build from the Velia origin. Static assets may be cached; screenshots are not sent for a second model or OCR request. No OCR work is done in the background or on Railway servers. License notices live alongside the pinned assets at `/web/page-ocr-v1/LICENSES.txt`.

QA: use a fixture showing “Обратная доставка стоит 49 лир”; ask how much return shipping costs. Verify the highlight lands on the words in the crop, changing 49 to 79 does not produce a highlight, and closing the evidence dialog stops any active worker. Repeat on Android, and test a site whose phone screenshot needs a different language. Deploy and real-device QA are separate from the automated fixtures.

## Before paying
“Перед оплатой” is available in Velia Agent and in the Android share review for a screenshot or selected text. Show only the checkout summary. For screenshots the user must crop the region, and for both input types the user confirms the selection and question contain no payment credentials or personal details. Pasted text is checked locally for likely card numbers, payment codes, and clearly labeled account details before any request; this is not a guarantee of redaction. No screenshot is checked automatically for credentials, so the manual review is required.

The existing Flash no-search/no-missions pipeline reports what is payable today, visible components, future charges or renewals only if shown, and what cannot be read. It cannot navigate, submit a form, verify a merchant, or pay. The original explanation is saved in a private “Перед оплатой” chat. The existing evidence button prioritizes the visible renewal and current total lines; screenshot OCR is still on demand in the browser. For clear itemized pasted text in a single supported currency, a conservative local integer check separately displays whether the visible figures reconcile. It abstains for incomplete, mixed, included or ambiguous charges. There is no added model call or background work.

QA: use fake amounts and no real credentials. Verify overlap-free examples: a one-time checkout, a free trial that changes to a monthly payment, a summary with a missing fee, and an unreadable renewal. For a synthetic payment code check that the share or paste flow does not submit. With a crop verify there is no button to send the entire screenshot and that editing the crop resets consent.

### Голосовое из WhatsApp, мои условия, повторная проверка

- **Голосовое из WhatsApp**: Velia Agent → «Голосовое из WhatsApp». Выберите сохранённый аудиофайл
  (до 5 МБ, включая OGG/OPUS) или вставьте расшифровку. Аудио передаётся в действующий канал ASR только
  после явного подтверждения. Проверенный и при необходимости исправленный текст отдельно отправляется на разбор;
  история чата содержит этот запрос и результат. Тема, просьба, срок и редактируемый черновик показаны отдельно.
  Черновик можно скопировать вручную. Доступа к WhatsApp, контактам и перепискам нет. При недоступности ASR
  работает ручная вставка текста. Появление Velia в меню Android для передачи именно аудиофайла не требуется.
- **Мои условия**: укажите один лимит с валютой и, если нужно, бесплатную доставку и отсутствие автопродления.
  Проверьте видимые условия оплаты вручную или извлеките однозначные строки из выделенного текста.
  Для снимка можно отдельно запросить разбор явно выбранного и обрезанного фрагмента, затем сверить и ввести значения.
  Проверка условий работает локально. Пропуск не считается совпадением, валюты не конвертируются.
- **Что изменилось?**: сохраните до пяти исходных вариантов с короткими метками. При повторном визите
  выберите соответствующую исходную запись и введите видимый итог, доставку и статус автопродления.
  Сравнение не заменяет исходную версию. Удаление или замена производится отдельной кнопкой.
  На сервер записи не уходят: сохраняются только метка, дата, три поля и настройки, отдельно для аккаунта
  в текущем браузере. Нет мониторинга, автоматического обновления, авторизации сайта, оплаты и сообщений.

### Разбери мои мысли

Откройте Velia Agent, продиктуйте мысль либо сразу выберите «Разбери мои мысли». В редакторе можно
добавлять голосовые фрагменты штатным распознаванием Velia или поправить текст вручную. Только
кнопка «Разобрать текст» отправляет проверенный черновик в существующий закрытый режим Flash
(без поиска и вызова инструментов). Дела, идеи и явные просьбы напомнить появляются как редактируемые
предложения. Сам разбор не создаёт чат, документ, событие или напоминание.

Выбранные дела и идеи сохраняются как список либо заметка в существующем зашифрованном блокноте.
Каждое напоминание отдельно создаётся в Пульсе после явного нажатия и проверки даты, времени и пояса.
Предзаполнение дат консервативное: только дословная фраза из черновика в поддерживаемом формате.
Для «в пятницу» без времени его нужно выбрать самостоятельно. Доставка зависит от штатных настроек
Пульса; не требуется новый обработчик или служба. Закрытие очищает непринятый черновик.
