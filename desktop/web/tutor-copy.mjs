const en={
  title:'Study', description:'Build skills with a personal tutor and practice applying them on your own.', back:'Back to chat',
  goal:'What do you want to learn?', example:'For example, understand derivatives or speak confidently in interviews.',
  format:'How do you want to study?', solve:'Lessons and exercises', conversation:'Conversation practice', materials:'Study from your material',
  language:'Language for explanations', exerciseLanguage:'Conversation language', sourceLanguage:'Language of the material', auto:'Detect automatically',
  options:'Session settings', level:'Current level', unknown:'Assess me first', beginner:'Starting from scratch', intermediate:'I know the basics', advanced:'I have experience',
  duration:'Session length', minutes:n=>n+' min', pageFrom:'First PDF page', pageTo:'Last PDF page', chooseFile:'PDF, TXT, MD or DOCX',
  fileHelp:'Choose up to 16 PDF pages with selectable text. You can also paste an excerpt below.',
  pageHelp:'Leave the last page blank to use the rest of the PDF within the page limit.',
  paste:'Or paste your notes', materialHelp:'Text from your material is sent to the selected model during your lessons.',
  badFile:'Choose a PDF, TXT, MD or DOCX file under 15 MB.', missingFile:'Attach a file or paste an excerpt to start.',
  badPages:'Choose an existing PDF page range of up to 16 pages.', tooMuchText:'Choose a shorter excerpt of up to 44,000 characters.',
  unreadable:'Could not extract text. Try a PDF with selectable text or paste an excerpt.',
  resumeChoose:'Choose a course to continue', resumeMissing:'No exact course match', resumeEmpty:'You have no saved courses yet.', resumeExercise:'Saved exercise',
  create:'Create course', preparing:'Preparing your course…', courses:'My courses', continue:'Continue', all:'All courses', diagnostic:'Initial assessment',
  diagnosticHelp:'Three short questions help Velia find your starting point.', questions:'Prepare questions', preparingQuestions:'Preparing questions…',
  answer:n=>'Answer '+n, skip:'I don’t know yet', plan:'Create study plan', planning:'Reviewing answers and building your plan…',
  solved:'Solved independently', helped:'Solved with a hint', correct:'Correct', partial:'Partly correct', incorrect:'Needs more practice',
  task:'Your exercise', hint:'Hint', showHint:'Show hint', reply:'Your answer', grade:'Check my answer', grading:'Checking your answer…',
  reviewTitle:'Review', transferTitle:'Apply what you learned', next:'Next topic', review:'Start review', transfer:'Try a new situation',
  lesson:'Start lesson', practice:'Practice again', preparingExercise:'Preparing an exercise…', finished:'Study plan completed',
  finishedHelp:'Your next reviews will appear here as they become due.', map:'Skill map', progress:(done,total)=>done+' of '+total+' skills demonstrated independently',
  assessment:'Assessment results', inPractice:n=>'Practice · '+n+' attempts', shown:date=>'Demonstrated · Review on '+date,
  pending:'Initial exercise solved · Application check next', untested:'Awaiting practice', remind:'Remind me to review', evidence:'Answer history',
  latest:'Latest attempt', topic:'Topic', manage:'Manage course', refresh:'Refresh course', remove:'Delete course', confirm:'Delete this course and its study history?',
  source:'Course material', sourceQuotes:'From your material', page:n=>'Page '+n, listen:'Listen', record:'Record answer', finishRecording:'Finish recording',
  transcribing:'Transcribing…', voiceHint:'Review or edit your transcript before submitting.',
  audioError:'Voice is unavailable for this attempt. You can type your answer.', pronunciation:'Feedback uses your transcript.',
  incomplete:'The model returned an incomplete lesson. Try again.', stopped:'The model did not finish the lesson. Try again.',
  fallback:'Could not open the course. Try again.', tutor_conflict:'The course changed in another tab. Refresh and try again.',
  tutor_evidence_unverified:'Velia’s quote did not match your answer. Try checking the answer again.',
  tutor_source_unverified:'The model’s quote could not be matched to the material. Try generating the exercise again.',
  tutor_repeated_exercise:'Velia repeated an earlier exercise. Try generating a different one.',
  tutor_invalid:'The lesson could not be saved. Try again.', tutor_not_found:'This course was not found in your account.',
  tutor_limit:'The course or material exceeds its storage limit.', tutor_unavailable:'Courses are temporarily unavailable.',
};

const ru={
  title:'Учёба', description:'Осваивай навыки с персональным преподавателем и применяй их на практике.', back:'К диалогу',
  goal:'Что хочешь освоить?', example:'Например, понять производные или уверенно проходить собеседования.',
  format:'Как хочешь заниматься?', solve:'Уроки и задачи', conversation:'Разговорная практика', materials:'Занятия по своему материалу',
  language:'Язык объяснений', exerciseLanguage:'Язык разговора', sourceLanguage:'Язык материала', auto:'Определить автоматически',
  options:'Настройки занятия', level:'Текущий уровень', unknown:'Определи по ответам', beginner:'Начинаю с нуля', intermediate:'Знаю основы', advanced:'Есть опыт',
  duration:'Время на занятие', minutes:n=>n+' мин', pageFrom:'Первая страница PDF', pageTo:'Последняя страница PDF', chooseFile:'PDF, TXT, MD или DOCX',
  fileHelp:'Выбери до 16 страниц PDF с выделяемым текстом. Можно вставить отрывок ниже.',
  pageHelp:'Если последняя страница не задана, Велия возьмёт остаток PDF в пределах лимита страниц.',
  paste:'Или вставь конспект', materialHelp:'На занятии текст из материала передаётся выбранной модели.',
  badFile:'Выбери PDF, TXT, MD или DOCX размером до 15 МБ.', missingFile:'Прикрепи файл или вставь отрывок.',
  badPages:'Проверь номера страниц. За раз можно выбрать до 16 страниц PDF.', tooMuchText:'Выбери отрывок длиной до 44 000 знаков.',
  unreadable:'Не удалось извлечь текст. Попробуй PDF с выделяемым текстом или вставь отрывок.',
  resumeChoose:'Какой курс продолжим?', resumeMissing:'Точного совпадения нет', resumeEmpty:'Сохранённых курсов пока нет.', resumeExercise:'Сохранённое задание',
  create:'Создать курс', preparing:'Готовлю курс…', courses:'Мои курсы', continue:'Продолжить', all:'Все курсы', diagnostic:'Начальная диагностика',
  diagnosticHelp:'Три коротких вопроса помогут Велии подобрать стартовый уровень.', questions:'Подготовить вопросы', preparingQuestions:'Готовлю вопросы…',
  answer:n=>'Ответ '+n, skip:'Пока не знаю', plan:'Составить план обучения', planning:'Проверяю ответы и составляю план…',
  solved:'Решено самостоятельно', helped:'Решено с подсказкой', correct:'Верно', partial:'Частично верно', incorrect:'Нужно доработать',
  task:'Твоё задание', hint:'Подсказка', showHint:'Показать подсказку', reply:'Твой ответ', grade:'Проверить ответ', grading:'Проверяю ответ…',
  reviewTitle:'Повторение', transferTitle:'Применение навыка', next:'Следующая тема', review:'Начать повторение', transfer:'Попробовать в новой ситуации',
  lesson:'Начать урок', practice:'Потренироваться ещё', preparingExercise:'Готовлю задание…', finished:'План пройден',
  finishedHelp:'Здесь появятся следующие повторения, когда придёт их время.', map:'Карта навыков',
  progress:(done,total)=>done+' из '+total+' навыков подтверждены самостоятельно',
  assessment:'Результат диагностики', inPractice:n=>'Практика · попыток '+n, shown:date=>'Подтверждён · Повторение '+date,
  pending:'Задание решено · Дальше проверка применения', untested:'Ожидает практики',
  remind:'Напомнить о повторении', evidence:'История ответов', latest:'Последняя попытка', topic:'Тема',
  manage:'Управление курсом', refresh:'Обновить курс', remove:'Удалить курс', confirm:'Удалить курс и его историю занятий?',
  source:'Материал курса', sourceQuotes:'Из материала', page:n=>'Страница '+n, listen:'Прослушать', record:'Записать ответ',
  finishRecording:'Завершить запись', transcribing:'Распознаю речь…', voiceHint:'Проверь и при необходимости поправь текст перед отправкой.',
  audioError:'Голос сейчас недоступен. Можно ввести ответ текстом.', pronunciation:'Обратная связь строится по расшифровке.',
  incomplete:'Модель вернула неполный урок. Попробуй ещё раз.', stopped:'Модель не завершила урок. Попробуй ещё раз.',
  fallback:'Не удалось открыть обучение. Попробуй ещё раз.', tutor_conflict:'Курс изменился в другой вкладке. Обнови его перед повтором.',
  tutor_evidence_unverified:'Цитата Велии не совпала с ответом. Попробуй проверить его ещё раз.',
  tutor_source_unverified:'Цитата модели не найдена в материале. Попробуй подготовить задание ещё раз.',
  tutor_repeated_exercise:'Велия повторила прежнее задание. Попробуй подготовить другое.',
  tutor_invalid:'Не удалось сохранить урок. Попробуй ещё раз.', tutor_not_found:'Курс не найден в твоём аккаунте.',
  tutor_limit:'Курс или материал превышает лимит хранения.', tutor_unavailable:'Курсы временно недоступны.',
};

export const tutorLocale=(language=globalThis.navigator?.language||'en')=>/^ru(?:-|$)/iu.test(language)?'ru':'en';
export const tutorCopy=locale=>locale==='ru'?ru:en;

const languages=['ar','bn','cs','da','de','el','en','en-GB','es','es-MX','fa','fi','fr','he','hi','hu','id','it','ja',
  'kk','ko','ms','nl','no','pl','pt','pt-BR','ro','ru','sk','sv','sw','ta','th','tr','uk','ur','vi','zh'];

export function languageOptions(locale){
  const names=new Intl.DisplayNames([locale],{type:'language'});
  return languages.map(code=>[code,names.of(code)]).sort((a,b)=>a[1].localeCompare(b[1],locale));
}

export function lessonLanguage(language){
  const canonical=String(language||'').toLowerCase();
  return languages.find(code=>code.toLowerCase()===canonical)||languages.find(code=>code===canonical.split('-')[0])||'en';
}
