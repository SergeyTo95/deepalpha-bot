// FinRobot-style fixed analyst -> reviewer -> owner review; uses native Missions.
// No upstream FinRobot code, new provider or execution authority.
const MODELS=new Set(['velia-flash','velia-quantum','velia-pro']);
export function financeMission({role,goal,model,includeLedger=false,period='month',format='pdf',timeZone,requestId}){
  const roles={
    cfo:'Финансовый директор',accountant:'Бухгалтер',investor:'Инвестиционный аналитик',
    economist:'Экономист',quant:'Количественный аналитик',risk:'Риск-аналитик',
    auditor:'Аудитор',planner:'Финансовый планировщик',tax:'Налоговый помощник'
  };
  if(!Object.hasOwn(roles,role)||typeof goal!=='string'||!goal.trim()||goal.length>3000||
     !MODELS.has(model)||!['all','today','week','month','year'].includes(period)||
     !['pdf','docx'].includes(format)||typeof includeLedger!=='boolean'||
     typeof timeZone!=='string'||!timeZone||typeof requestId!=='string'||!requestId)
    throw new Error('Проверь роль, задачу, модель и параметры.');
  const title='Finance: '+roles[role],steps=[];
  const push=(title,tool,args)=>{const id='s'+(steps.length+1);steps.push({id,title,tool,arguments:args});return id;};
  if(includeLedger)push('Получить финансовую сводку','finance.report',{query:{preset:period}});
  push('Подготовить анализ','text.draft',{instruction:'Роль: '+roles[role]+'. Подготовь анализ задачи. Используй только предоставленные данные и результаты предыдущих шагов; отделяй факты, сценарии и неизвестное. Не выдумывай котировки, доходность, законодательство или ссылки. Для налогов укажи ограничения юрисдикции. Никаких сделок или платежей.'});
  const checked=push('Проверить выводы и исправить отчёт','text.draft',{instruction:'Роль: независимый финансовый рецензент. Проверь предыдущий черновик и исходные данные: арифметику, единицы, валюты, даты, полноту, допущения. Исправь подтверждённые ошибки, явно перечисли непроверенное. Верни полный исправленный отчёт, а не только список замечаний. Не называй проверку независимой внешней аудиторской экспертизой.'});
  push('Проверка владельцем','review',{source_step:checked});
  push('Подготовить документ','document.export',{source_step:checked,format,title});
  return {goal:goal.trim(),model,time_zone:timeZone,request_id:requestId,plan:{title,steps}};
}
