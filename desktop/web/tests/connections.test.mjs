import test from 'node:test';
import assert from 'node:assert/strict';
import {cloudProvider,runCloudAgent,connectionRequest,directGoogleTask,unsupportedGoogleKeepIntent} from '../connections.mjs';

test('calendar-scoped CRM handoff cannot call unrelated Google tools',async()=>{
  const original=globalThis.fetch,calls=[];
  try{
    globalThis.fetch=async(url,options)=>{
      calls.push(url);
      if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'calendar_events_list',description:'List calendar'},{name:'docs_create',description:'Create document'}]});
      throw Error('An unrelated tool must not be called');
    };
    await assert.rejects(runCloudAgent({provider:'google',model:'velia-pro',user:{content:'Назначь встречу',requestId:'request'},history:[],signal:new AbortController().signal,
      allowedTools:['calendar_events_list','calendar_freebusy','calendar_event_create'],progress:()=>{},persist:async()=>{},
      request:async()=>new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify({tool:'docs_create',arguments:{title:'Unexpected'}})},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}})}),/недоступен/);
    assert.equal(calls.some(url=>url.endsWith('/call')),false);
  }finally{globalThis.fetch=original;}
});

test('cloud requests distinguish provider actions from general questions',()=>{
  assert.equal(cloudProvider('Проверь деплой на Railway'),'railway');
  assert.equal(cloudProvider('Покажи мои проекты в Vercel'),'vercel');
  assert.equal(cloudProvider('Что такое Vercel?'),null);
  assert.equal(cloudProvider('Найди письма в Gmail'),'google');
  assert.equal(cloudProvider('Сохрани план в Notion'),'notion');
  assert.equal(cloudProvider('Обнови описание товара в Shopify'),'shopify');
  assert.equal(cloudProvider('Покажи мои встречи в календаре на завтра'),'google');
  assert.equal(cloudProvider('Назначь встречу на следующей неделе'),'google');
  assert.equal(cloudProvider('Что такое Google Calendar?'),null);
  assert.equal(cloudProvider('Сравни Railway и Vercel'),null);
});

for(const provider of ['railway','vercel','google','notion','shopify'])for(const model of ['velia-flash','velia-quantum','velia-pro']){
  test(provider+' tasks use '+model+' and authoritative tool results',async()=>{
    const original=globalThis.fetch,calls=[];
    try{
      globalThis.fetch=async(url,options)=>{
        calls.push({url,data:options.body&&JSON.parse(options.body)});
        if(url.endsWith('/verify'))return Response.json({ok:true,connected:true,connection_id:'connection-1'});
        if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'list_projects',description:'List projects',inputSchema:{type:'object'}}]});
        assert.ok(url.endsWith('/call'));
        return Response.json({ok:true,isError:false,text:'{"projects":[{"id":"project-1"}]}'});
      };
      const plans=[{tool:'list_projects',arguments:{}},{answer:'Найден проект project-1.'}];
      const user={role:'user',content:'Покажи мои проекты',requestId:'request-1234'};
      const answer=await runCloudAgent({provider,model,user,history:[user],signal:new AbortController().signal,progress:()=>{},persist:async()=>{},
        request:async(path,payload)=>{
          assert.equal(path,'connections/'+provider+'/plan');assert.equal(payload.model,model);
          if(plans.length===1)assert.ok(payload.messages.at(-1).content.includes('project-1'));
          const event={choices:[{delta:{content:JSON.stringify(plans.shift())},finish_reason:'stop'}]};
          return new Response('data: '+JSON.stringify(event)+'\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
        }});
      assert.equal(answer,'Найден проект project-1.');assert.equal(calls.filter(call=>call.url.endsWith('/call')).length,1);
      await assert.rejects(runCloudAgent({provider,user}),/уже выполнялось/);
    }finally{globalThis.fetch=original;}
  });
}

for (const approved of [true,false]) test('calendar create requires direct request and explicit approval: '+approved,async()=>{
  const previousFetch=globalThis.fetch,previousWindow=globalThis.window,calls=[];
  try{
    globalThis.window={confirm(message){assert.ok(message.includes('Investor call'));assert.ok(message.includes('2027-01-01'));return approved;}};
    globalThis.fetch=async(url,options)=>{
      calls.push(url);
      if(url.endsWith('/verify'))return Response.json({ok:true,connected:true,connection_id:'google-connection'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'calendar_event_create',description:'Create calendar event',inputSchema:{type:'object'}}]});
      assert.ok(url.endsWith('/call'));
      return Response.json({ok:true,isError:false,text:JSON.stringify({created:true,event:{id:'new-event',url:'https://www.google.com/calendar/event?eid=test'}})});
    };
    const event={title:'Investor call',start:'2027-01-01T12:00:00+03:00',end:'2027-01-01T13:00:00+03:00'};
    let plans=0;
    const user={role:'user',content:'Создай встречу Investor call',requestId:'calendar-req-1'};
    const answer=await runCloudAgent({provider:'google',model:'velia-flash',user,history:[user],signal:new AbortController().signal,
      progress:()=>{},persist:async()=>{},request:async()=>{
        assert.equal(++plans,1,'creation must finish from the Calendar receipt');
        const plan={tool:'calendar_event_create',arguments:event};
        return new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify(plan)},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n',
          {headers:{'Content-Type':'text/event-stream'}});
      }});
    assert.equal(calls.filter(url=>url.endsWith('/call')).length,approved?1:0);
    assert.ok(answer.includes(approved?'Создала':'отменено'));
    if(approved)assert.match(answer,/\[Открыть событие в Google Calendar\]\(https:\/\/www\.google\.com\/calendar\/event\?eid=test\)/);
    assert.ok(!answer.includes('new-event'));
  }finally{globalThis.fetch=previousFetch;globalThis.window=previousWindow;}
});

test('a calendar read request cannot silently create an event',async()=>{
  const previousFetch=globalThis.fetch,previousWindow=globalThis.window;
  try{
    globalThis.window={confirm(){throw Error('unexpected confirmation');}};
    let writes=0;
    globalThis.fetch=async(url)=>{
      if(url.endsWith('/verify'))return Response.json({ok:true,connected:true,connection_id:'google-connection'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'calendar_event_create',description:'Create event',inputSchema:{type:'object'}}]});
      writes++;return Response.json({ok:true});
    };
    const user={role:'user',content:'Покажи мои встречи',requestId:'calendar-req-2'};
    const answer=await runCloudAgent({provider:'google',model:'velia-flash',user,history:[user],signal:new AbortController().signal,
      progress:()=>{},persist:async()=>{},request:async()=>new Response(
        'data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify({tool:'calendar_event_create',arguments:{title:'Unwanted',start:'2027-01-01T12:00:00+03:00',end:'2027-01-01T13:00:00+03:00'}})},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n',
        {headers:{'Content-Type':'text/event-stream'}})});
    assert.equal(writes,0);assert.match(answer,/прямо создать/);
  }finally{globalThis.fetch=previousFetch;globalThis.window=previousWindow;}
});


test('calendar write replay warns about possible existing event before making requests',async()=>{
  const previous=globalThis.fetch;
  let calls=0;
  try {
    globalThis.fetch=async()=>{calls++;throw Error('replay must not trigger an API call');};
    const user={role:'user',content:'создай завтра в 15:00 событие «Тест Velia»',connectionAttempted:true};
    await assert.rejects(runCloudAgent({provider:'google',model:'velia-flash',user,
      history:[user],signal:new AbortController().signal,persist:async()=>{},progress:()=>{},request:async()=>{}}),
      /Сначала проверь Google Calendar/);
    assert.equal(calls,0);
  }finally{globalThis.fetch=previous;}
});


for (const model of ['velia-flash','velia-quantum','velia-pro']) test('Gmail draft confirmation is authoritative: '+model,async()=>{
  const previous=globalThis.fetch,calls=[];
  try {
    globalThis.fetch=async(url)=>{
      calls.push(url);
      if(url.endsWith('/verify'))return Response.json({ok:true,connected:true,connection_id:'google-current'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'gmail_draft',description:'Create draft',inputSchema:{type:'object'}}]});
      return Response.json({ok:true,isError:false,text:JSON.stringify({draft_id:'draft-1',sent:false})});
    };
    let plans=0;
    const user={role:'user',content:'Создай черновик Gmail',requestId:'gmail-req-1'};
    const answer=await runCloudAgent({provider:'google',model,user,history:[user],signal:new AbortController().signal,
      progress:()=>{},persist:async()=>{},request:async()=>{
        assert.equal(++plans,1);
        const plan={tool:'gmail_draft',arguments:{to:'client@example.com',subject:'Test',body:'Test'}};
        return new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify(plan)},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
      }});
    assert.match(answer,/Создала черновик в Gmail/);
    assert.match(answer,/не отправлено/);
    assert.equal(calls.filter(url=>url.endsWith('/call')).length,1);
    await assert.rejects(runCloudAgent({provider:'google',user}),/черновики Gmail/);
  }finally{globalThis.fetch=previous;}
});


for (const [code,expected] of [
  ['connection_execution_uncertain',/черновики Gmail/],
  ['connection_gmail_api_disabled',/Gmail API/],
  ['connection_gmail_permissions_required',/разрешения для Gmail/],
  ['connection_gmail_rate_limited',/Gmail временно ограничил/]
]) test('Gmail error message: '+code,async()=>{
  const previous=globalThis.fetch;
  try {
    globalThis.fetch=async()=>Response.json({ok:false,error:code},{status:code.endsWith('uncertain')?409:403});
    await assert.rejects(connectionRequest('google','call',{name:'gmail_draft'}),expected);
  }finally{globalThis.fetch=previous;}
});


for(const model of ['velia-flash','velia-quantum','velia-pro']) for(const tool of ['docs_create','sheets_create']){
  test('Google file creation returns authoritative receipt in existing Gmail chat: '+model+' '+tool,async()=>{
    const previous=globalThis.fetch,calls=[];
    const isDoc=tool==='docs_create';
    try{
      globalThis.fetch=async(url,options)=>{
        calls.push({url,data:options.body&&JSON.parse(options.body)});
        if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
        if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:tool,description:'Create Google file'}]});
        assert.ok(url.endsWith('/call'));
        return Response.json({ok:true,isError:false,text:JSON.stringify(isDoc?{document_id:'doc-1',url:'https://untrusted.example/'}:{spreadsheet_id:'sheet-1'})});
      };
      const oldUser={role:'user',content:'Создай черновик Gmail',requestId:'previous-mail-1234',connectionAttempted:true,connectionTool:'gmail_draft'};
      const oldAnswer={role:'assistant',content:'Создала черновик в Gmail.'};
      const user={role:'user',content:isDoc?'Создай документ в Google Docs':'Создай таблицу в Google Sheets',requestId:'new-file-1234'};
      let plans=0;
      const answer=await runCloudAgent({provider:'google',model,user,history:[oldUser,oldAnswer,user],signal:new AbortController().signal,
        progress:()=>{},persist:async()=>{},request:async()=>{
          assert.equal(++plans,1,'a verified creation must not depend on another model turn');
          const plan={tool,arguments:isDoc?{title:'QA',text:'Test'}:{title:'QA',rows:[['Test']]}};
          return new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify(plan)},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
        }});
      assert.match(answer,isDoc?/Создала документ в Google Docs/:/Создала таблицу в Google Sheets/);
      assert.ok(answer.includes(isDoc?'https://docs.google.com/document/d/doc-1/edit':'https://docs.google.com/spreadsheets/d/sheet-1/edit'));
      assert.ok(!answer.includes('untrusted.example'));
      const writes=calls.filter(c=>c.url.endsWith('/call'));assert.equal(writes.length,1);
      assert.equal(writes[0].data.request_id,'new-file-1234');
    }finally{globalThis.fetch=previous;}
  });
}
test('Google Docs missing receipt does not claim creation or retry the write',async()=>{
  const previous=globalThis.fetch,calls=[];
  try{
    globalThis.fetch=async(url)=>{
      calls.push(url);
      if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'docs_create',description:'Create document'}]});
      return Response.json({ok:true,isError:false,text:'{}'});
    };
    const user={role:'user',content:'Создай документ в Google Docs',requestId:'missing-id-1234'};
    const answer=await runCloudAgent({provider:'google',model:'velia-flash',user,history:[user],signal:new AbortController().signal,
      progress:()=>{},persist:async()=>{},request:async()=>new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify({tool:'docs_create',arguments:{title:'QA',text:'Test'}})},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}})});
    assert.match(answer,/Результат не подтверждён/);assert.doesNotMatch(answer,/Создала/);
    await assert.rejects(runCloudAgent({provider:'google',user}),/Проверь документы Google Docs/);
    assert.equal(calls.filter(url=>url.endsWith('/call')).length,1);
  }finally{globalThis.fetch=previous;}
});


test('Google Docs corrects model parameters before making any write in the same conversation',async()=>{
  const previous=globalThis.fetch,calls=[];
  const schema={type:'object',properties:{title:{type:'string'},text:{type:'string'}},required:['title','text'],additionalProperties:false};
  try{
    globalThis.fetch=async(url,options)=>{
      if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'docs_create',description:'Create document',inputSchema:schema}]});
      assert.ok(url.endsWith('/call'));calls.push(JSON.parse(options.body));
      return Response.json({ok:true,isError:false,text:JSON.stringify({document_id:'qa-doc'})});
    };
    const user={role:'user',content:'Создай документ в Google Docs для gmail client@example.com с названием VELIA QA Report 2 и напиши в нём: «Интеграция Google с VELIA проходит тестирование». Предоставь ссылку.',requestId:'qa-doc-request'};
    const plans=[{tool:'docs_create',arguments:{title:'VELIA QA Report 2',content:'Интеграция Google с VELIA проходит тестирование',email:'client@example.com'}},{tool:'docs_create',arguments:{title:'VELIA QA Report 2',text:'Интеграция Google с VELIA проходит тестирование'}}];
    const answer=await runCloudAgent({provider:'google',model:'velia-flash',user,history:[{role:'assistant',content:'Создала черновик Gmail.'},user],signal:new AbortController().signal,progress:()=>{},persist:async()=>{},request:async(path,payload)=>{
      assert.ok(payload.messages[0].content.includes('"inputSchema"'));
      if(plans.length===1){assert.equal(calls.length,0);assert.equal(user.connectionAttempted,undefined);assert.match(payload.messages.at(-1).content,/Google API не вызывался/);}
      const plan=plans.shift();
      return new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify(plan)},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
    }});
    assert.equal(calls.length,1);assert.deepEqual(calls[0].arguments,{title:'VELIA QA Report 2',text:'Интеграция Google с VELIA проходит тестирование'});
    assert.match(answer,/Создала документ/);
  }finally{globalThis.fetch=previous;}
});


test('Google definite preflight rejection allows repair but uncertain write never retries',async()=>{
  for(const uncertain of [false,true]){
    const previous=globalThis.fetch,calls=[];
    try{
      globalThis.fetch=async(url,options)=>{
        if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
        if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'docs_create',description:'Create document'}]});
        calls.push(JSON.parse(options.body));
        if(calls.length===1)return Response.json({ok:false,error:uncertain?'connection_execution_uncertain':'connection_invalid_arguments'},{status:uncertain?409:400});
        return Response.json({ok:true,isError:false,text:JSON.stringify({document_id:'qa-doc'})});
      };
      const user={role:'user',content:'Создай документ в Google Docs',requestId:'qa-repair-request'};
      let plans=0;
      const operation=runCloudAgent({provider:'google',model:'velia-flash',user,history:[user],signal:new AbortController().signal,progress:()=>{},persist:async()=>{},request:async()=>{
        if(++plans===2)assert.equal(user.connectionAttempted,undefined);
        return new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify({tool:'docs_create',arguments:{title:'QA',text:'Test'}})},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
      }});
      if(uncertain){await assert.rejects(operation,/Результат не подтверждён/);assert.equal(calls.length,1);assert.equal(plans,1);assert.equal(user.connectionAttempted,true);}
      else{assert.match(await operation,/Создала документ/);assert.equal(calls.length,2);assert.equal(plans,2);assert.notEqual(calls[0].operation_id,calls[1].operation_id);}
    }finally{globalThis.fetch=previous;}
  }
});


test('explicit Google Docs title and quoted body do not consume a model call',async()=>{
  const previous=globalThis.fetch,calls=[];
  try{
    globalThis.fetch=async(url,options)=>{
      if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'docs_create',description:'Create document'}]});
      calls.push(JSON.parse(options.body));
      return Response.json({ok:true,isError:false,text:JSON.stringify({document_id:'direct-doc'})});
    };
    const user={role:'user',content:'В Google Docs создай документ с названием VELIA QA Report и напиши в нём: «Интеграция Google с VELIA проходит тестирование».',requestId:'direct-doc-request'};
    const answer=await runCloudAgent({provider:'google',model:'velia-flash',user,history:[user],signal:new AbortController().signal,progress:()=>{},persist:async()=>{},request:async()=>{throw Error('No model call expected');}});
    assert.equal(calls.length,1);
    assert.deepEqual(calls[0].arguments,{title:'VELIA QA Report',text:'Интеграция Google с VELIA проходит тестирование'});
    assert.match(answer,/Создала документ/);
  }finally{globalThis.fetch=previous;}
});


test('Drive literal read obtains fresh Google data without a model or write and can be repeated',async()=>{
  const previous=globalThis.fetch,calls=[];
  try{
    globalThis.fetch=async(url,options)=>{
      if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'drive_search',description:'Search'},{name:'drive_read',description:'Read'}]});
      const body=JSON.parse(options.body);calls.push(body);
      const file={id:'real-doc',name:'VELIA QA Report 2',mimeType:'application/vnd.google-apps.document'};
      const result=body.name==='drive_search'?{files:[file]}:{file,text:'A new marker not in history'};
      return Response.json({ok:true,isError:false,text:JSON.stringify(result)});
    };
    const user={role:'user',content:'Найди на моём Google Drive документ VELIA QA Report 2, открой его и покажи содержимое. Новый документ не создавай.',requestId:'drive-read-request',connectionAttempted:true,connectionTool:'drive_read'};
    for(let i=0;i<2;i++){
      const answer=await runCloudAgent({provider:'google',model:'velia-flash',user,history:[{role:'assistant',content:'Old text'},user],signal:new AbortController().signal,progress:()=>{},persist:async()=>{},request:async()=>{throw Error('No model call expected');}});
      assert.match(answer,/A new marker not in history/);assert.match(answer,/docs.google.com\/document\/d\/real-doc\/edit/);
    }
    assert.deepEqual(calls.map(c=>c.name),['drive_search','drive_read','drive_search','drive_read']);
    assert.notEqual(calls[0].request_id,calls[2].request_id);
  }finally{globalThis.fetch=previous;}
});


test('Drive duplicates show real links and dates; explicit link reads only that file',async()=>{
  const previous=globalThis.fetch,calls=[];
  try{
    const files=['doc-A','doc-B'].map(id=>({id,name:'QA',mimeType:'application/vnd.google-apps.document',modifiedTime:'2026-12-04T12:00:00Z'}));
    globalThis.fetch=async(url,options)=>{
      if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'drive_search',description:'Search'},{name:'drive_read',description:'Read'}]});
      const body=JSON.parse(options.body);calls.push(body);
      const result=body.name==='drive_search'?{files}:{file:files[1],text:'Verified text'};
      return Response.json({ok:true,isError:false,text:JSON.stringify(result)});
    };
    const execute=content=>runCloudAgent({provider:'google',model:'velia-flash',user:{role:'user',content,requestId:'duplicate-read'},history:[],signal:new AbortController().signal,progress:()=>{},persist:async()=>{},request:async()=>{throw Error('No model call expected');}});
    const choices=await execute('Найди на моём Google Drive документ QA, открой его и покажи содержимое. Новый документ не создавай.');
    assert.match(choices,/doc-A\/edit/);assert.match(choices,/doc-B\/edit/);assert.match(choices,/2026-12-04/);
    assert.equal(calls.length,1);assert.deepEqual(calls[0].arguments,{query:'QA',exact_document:true});
    const answer=await execute('Прочитай документ Google Docs по ссылке: https://docs.google.com/document/d/doc-B/edit');
    assert.match(answer,/Verified text/);assert.equal(calls.length,2);assert.equal(calls[1].name,'drive_read');assert.deepEqual(calls[1].arguments,{file_id:'doc-B'});
    for(const link of ['https://docs.google.com/document/d/doc-B?tab=t.0. Покажи его содержимое','https://docs.google.com/document/d/doc-B/edit?usp=sharing. Покажи его содержимое.','https://docs.google.com/document/d/doc-B/view#heading=h.test']){
      const count=calls.length;
      const actual=await execute('Прочитай документ Google Docs по ссылке:'+link);
      assert.match(actual,/Verified text/);assert.match(actual,/Содержимое, полученное от Google/);
      assert.equal(calls.length,count+1);assert.equal(calls[count].name,'drive_read');assert.deepEqual(calls[count].arguments,{file_id:'doc-B'});
    }
  }finally{globalThis.fetch=previous;}
});


test('natural Drive title reads and numbered choices stay bound to last result and Google account',async()=>{
  const previous=globalThis.fetch,calls=[];
  let connection='google-current',choiceData;
  const files=['doc-A','doc-B'].map(id=>({id,name:'QA Report 2',mimeType:'application/vnd.google-apps.document'}));
  try{
    globalThis.fetch=async(url,options)=>{
      if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:connection});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'drive_search',description:'Search'},{name:'drive_read',description:'Read'}]});
      const body=JSON.parse(options.body);calls.push(body);
      const result=body.name==='drive_search'?{files}:{file:files.find(file=>file.id===body.arguments.file_id),text:'New content from provider'};
      return Response.json({ok:true,isError:false,text:JSON.stringify(result)});
    };
    const execute=(content,history=[])=>runCloudAgent({provider:'google',model:'velia-flash',user:{role:'user',content,requestId:'title-choices'},history,signal:new AbortController().signal,progress:()=>{},persist:async()=>{},onDriveChoices:data=>{choiceData=data;},request:async()=>{throw Error('No model call expected');}});
    for(const prompt of ['Открой документ QA Report 2 в Google Drive','Прочитай файл «QA Report 2» на моём Google Drive','На Google Drive найди документ QA Report 2','Покажи содержимое документа QA Report 2','Найди на моём Google Drive документ QA Report 2, открой его и покажи содержимое. Новый документ не создавай.']){
      assert.match(await execute(prompt),/Открой первый документ/);
      assert.deepEqual(calls.at(-1).arguments,prompt.startsWith('Прочитай файл')?{query:'QA Report 2',exact_name:true}:{query:'QA Report 2',exact_document:true});
    }
    assert.equal(cloudProvider('Открой документ QA Report 2 в Google Drive'),'google');
    const history=[{role:'assistant',content:'Choices',googleDriveChoices:choiceData}];
    assert.match(await execute('Открой второй документ',history),/New content from provider/);
    assert.deepEqual(calls.at(-1).arguments,{file_id:'doc-B'});
    const count=calls.length;
    assert.match(await execute('Открой документ 9',history),/Такого номера нет/);
    assert.match(await execute('Открой первый документ',[...history,{role:'assistant',content:'Unrelated answer'}]),/Сначала попроси/);
    connection='other-account';
    assert.match(await execute('Открой первый документ',history),/Сначала попроси/);
    assert.equal(calls.length,count);
  }finally{globalThis.fetch=previous;}
});


test('Drive photo and PDF title reads use exact file search and verified receipts',async()=>{
  const original=globalThis.fetch,calls=[];
  let preview;
  const photo={id:'photo-1',name:'Holiday.jpg',mimeType:'image/jpeg'},pdf={id:'pdf-1',name:'Invoice.pdf',mimeType:'application/pdf'};
  try{
    globalThis.fetch=async(url,options)=>{
      if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'drive_search',description:'Search'},{name:'drive_read',description:'Read'}]});
      const body=JSON.parse(options.body);calls.push(body);
      const result=body.name==='drive_search'?{files:[body.arguments.query==='Holiday'?photo:pdf]}:body.arguments.file_id===photo.id?{file:photo,image_preview:'/9j/AA==',width:100,height:100}:{file:pdf,text:'Invoice from Drive',truncated:true};
      return Response.json({ok:true,isError:false,text:JSON.stringify(result)});
    };
    const execute=content=>runCloudAgent({provider:'google',model:'velia-flash',user:{role:'user',content,requestId:'drive-files'},history:[],signal:new AbortController().signal,progress:()=>{},persist:async()=>{},onDrivePreview:p=>{preview=p;},request:async()=>{throw Error('No model call expected');}});
    assert.match(await execute('Покажи фото Holiday в Google Drive'),/100 × 100/);
    assert.equal(preview.name,photo.name);
    assert.deepEqual(calls[0].arguments,{query:'Holiday',exact_name:true});
    assert.match(await execute('Прочитай файл Invoice.pdf на Google Drive'),/Invoice from Drive/);
    assert.deepEqual(calls[2].arguments,{query:'Invoice.pdf',exact_name:true});
  }finally{globalThis.fetch=original;}
});

test('named budget append reads actual rows, computes exact profit and prevents a duplicate',async()=>{
  const previous=globalThis.fetch,calls=[],values=[['Название','Доход','Расход'],['Проект A',1500,500],['Проект B',2000,700]];
  try{
    globalThis.fetch=async(url,options)=>{
      if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:['drive_search','sheets_read','sheets_write'].map(name=>({name,description:name}))});
      const body=JSON.parse(options.body);calls.push(body);
      let receipt;
      if(body.name==='drive_search')receipt={files:[{id:'sheet-1',name:'VELIA QA Budget',mimeType:'application/vnd.google-apps.spreadsheet'}]};
      else if(body.name==='sheets_read')receipt={values};
      else{
        assert.equal(body.arguments.range,'A4:C4');values.push(body.arguments.rows[0]);
        receipt={spreadsheetId:'sheet-1',updatedCells:3};
      }
      return Response.json({ok:true,isError:false,text:JSON.stringify(receipt)});
    };
    const execute=()=>runCloudAgent({provider:'google',model:'velia-flash',user:{role:'user',content:'В таблице VELIA QA Budget добавь строку: Проект C — доход 3000, расход 1000. Сохрани изменения и пересчитай общую прибыль',requestId:crypto.randomUUID()},history:[],signal:new AbortController().signal,progress:()=>{},persist:async()=>{},request:async()=>{throw Error('Model must not calculate or select target');}});
    assert.match(await execute(),/Общая прибыль: 4300/);
    assert.deepEqual(calls.map(c=>c.name),['drive_search','sheets_read','sheets_write','sheets_read']);
    assert.match(await execute(),/повторно не добавляла/);
    assert.equal(calls.filter(c=>c.name==='sheets_write').length,1);
  }finally{globalThis.fetch=previous;}
});


test('explicit Russian Google Tasks date bypasses model planning',()=>{
  const prompt='Создай в Google Tasks задачу "VELIA QA Task" на 5 декабря 2026 года с описанием "Проверить интеграцию Google с VELIA"';
  assert.equal(cloudProvider(prompt),'google');
  assert.deepEqual(directGoogleTask(prompt),{tool:'tasks_create',arguments:{title:'VELIA QA Task',due:'2026-12-05',notes:'Проверить интеграцию Google с VELIA'}});
  assert.equal(directGoogleTask(prompt.replace('5 декабря','31 февраля')),null);
  assert.equal(cloudProvider('Отметь задачу в Google Tasks выполненной'),'google');
});

test('Standalone Google Keep operations are unsupported without affecting other Google services',()=>{
  for(const prompt of ['Создай в моём Google Keep заметку с названием «VELIA QA Keep Final»','Велия, найди заметку в Google Keep','Read my notes in Google Keep','Обнови заметку в Google Keep','Удали заметку Google Keep'])assert.equal(unsupportedGoogleKeepIntent(prompt),true);
  for(const prompt of ['Что такое Google Keep?','Сравни Google Keep и Tasks','Создай задачу в Google Tasks','Создай документ в Google Docs','Как создать заметку в Google Keep?','Создай документ в Google Docs с текстом «Google Keep заметка»','Создай заметку в Google Tasks и Google Keep'])assert.equal(unsupportedGoogleKeepIntent(prompt),false);
  for(const prompt of ['Создай задачу в Google Tasks','Создай документ в Google Docs','Создай событие в Google Calendar','Найди файл в Google Drive','Создай таблицу в Google Sheets','Создай контакт в Google Contacts','Создай черновик Gmail'])assert.equal(cloudProvider(prompt),'google');
});


test('Google planner retains original English request after Russian tool results',async()=>{
  const original=globalThis.fetch,calls=[];
  const prompt='Check my Gmail inbox and show me the subjects of my three most recent emails';
  try{
    globalThis.fetch=async(url,options)=>{
      if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'gmail_search',description:'Find messages',inputSchema:{type:'object',properties:{query:{type:'string'}},required:['query']}}]});
      assert.ok(url.endsWith('/call'));calls.push(JSON.parse(options.body));
      return Response.json({ok:true,isError:false,text:JSON.stringify({messages:[{subject:'QA result'}]})});
    };
    let n=0;
    const user={role:'user',content:prompt,requestId:'english-gmail-test'};
    const answer=await runCloudAgent({provider:'google',model:'velia-flash',user,history:[{role:'assistant',content:'Привет!'}],signal:new AbortController().signal,
      progress:()=>{},persist:async()=>{},request:async(path,payload)=>{
        assert.match(payload.messages[0].content,/language of the original end-user request/);
        if(n===0)assert.equal(payload.messages.at(-1).content,prompt);
        else{
          assert.match(payload.messages.at(-1).content,/Результат инструмента gmail_search/);
          assert.ok(payload.messages.at(-1).content.includes(prompt));
          assert.match(payload.messages.at(-1).content,/explicitly requested another answer or translation language/);
        }
        const plan=n++===0?{tool:'gmail_search',arguments:{query:'in:inbox'}}:{answer:'The latest email subject is QA result.'};
        return new Response('data: '+JSON.stringify({choices:[{delta:{content:JSON.stringify(plan)},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n',{headers:{'Content-Type':'text/event-stream'}});
      }});
    assert.equal(answer,'The latest email subject is QA result.');
    assert.equal(calls.length,1);
    assert.equal(n,2);
  }finally{globalThis.fetch=original;}
});


for (const approved of [true,false]) test('existing self-addressed Gmail draft requires confirmation: '+approved,async()=>{
  const original=globalThis.fetch,oldWindow=globalThis.window,calls=[];
  const prompt='Send the draft "VELIA QA Gmail" to my own email address';
  try{
    assert.equal(cloudProvider(prompt),'google');
    globalThis.window={confirm(message){assert.match(message,/VELIA QA Gmail/);assert.match(message,/self@example.com/);return approved;}};
    globalThis.fetch=async(url,options)=>{
      if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-current'});
      if(url.endsWith('/tools'))return Response.json({ok:true,tools:[{name:'gmail_self_draft_find'},{name:'gmail_self_draft_send'}]});
      assert.ok(url.endsWith('/call'));const data=JSON.parse(options.body);calls.push(data);
      const receipt=data.name==='gmail_self_draft_find'?{found:true,approval_id:'a'.repeat(32),subject:'VELIA QA Gmail',to:'self@example.com'}:{sent:true,message_id:'sent-123',subject:'VELIA QA Gmail',to:'self@example.com'};
      return Response.json({ok:true,isError:false,text:JSON.stringify(receipt)});
    };
    const user={role:'user',content:prompt,requestId:'gmail-send-test'};
    const answer=await runCloudAgent({provider:'google',model:'velia-flash',user,history:[user],signal:new AbortController().signal,progress:()=>{},persist:async()=>{},request:async()=>{throw Error('No model planning for sending');}});
    assert.equal(calls.length,approved?2:1);
    if(approved){assert.equal(calls[1].name,'gmail_self_draft_send');assert.equal(calls[1].arguments.confirmed,true);assert.match(answer,/Gmail confirmed/);}
    else assert.match(answer,/cancelled/);
  }finally{globalThis.fetch=original;globalThis.window=oldWindow;}
});


for(const uncertain of [true,false])test("English Docs receipt and uncertainty use request language: "+uncertain,async()=>{
  const old=globalThis.fetch,calls=[];
  try{
    globalThis.fetch=async(url,options)=>{
      if(url.endsWith("/verify"))return Response.json({ok:true,connection_id:"google-current"});
      if(url.endsWith("/tools"))return Response.json({ok:true,tools:[{name:"docs_create",description:"Create document",inputSchema:{type:"object",properties:{title:{type:"string"},text:{type:"string"}},required:["title","text"]}}]});
      assert.ok(url.endsWith("/call"));calls.push(JSON.parse(options.body));
      return uncertain?Response.json({ok:false,error:"connection_execution_uncertain"},{status:409}):Response.json({ok:true,isError:false,text:JSON.stringify({document_id:"english-doc"})});
    };
    const user={role:"user",content:'Create a Google Docs document named "QA" with the text "Test". Provide the link.',requestId:"english-doc-test"};
    const action=runCloudAgent({provider:"google",model:"velia-flash",user,history:[user],signal:new AbortController().signal,progress:()=>{},persist:async()=>{},request:async()=>{
      const plan={tool:"docs_create",arguments:{title:"QA",text:"Test"}};
      return new Response("data: "+JSON.stringify({choices:[{delta:{content:JSON.stringify(plan)},finish_reason:"stop"}]})+"\n\ndata: [DONE]\n\n",{headers:{"Content-Type":"text/event-stream"}});
    }});
    if(uncertain)await assert.rejects(action,/The result was not confirmed. Check your Google Docs documents/);
    else assert.match(await action,/I created the Google Docs document.*\n\n\[Open document\]/);
    assert.equal(calls.length,1);
  }finally{globalThis.fetch=old;}
});


test("Google receipt localization detects multilingual input and preserves exact links",async()=>{
  const {detectGoogleReplyLanguage,localizeGoogleText}=await import("../google-localization.mjs");
  const samples=[
    ["tr",'Google Docs belgesi oluştur ve metni yaz. Bağlantıyı göster.'],
    ["de",'Erstelle ein Google Docs Dokument mit dem Inhalt "Test".'],
    ["fr",'Crée un document Google Docs avec le contenu "Test". Donne le lien.'],
    ["es",'Crea un documento Google Docs con el contenido "Test". Proporciona el enlace.'],
    ["pt",'Crie um documento Google Docs com o conteúdo "Test". Forneça o link.'],
    ["it",'Crea un documento Google Docs con il contenuto "Test". Fornisci il collegamento.'],
    ["uk",'Створи документ Google Docs та покажи посилання.'],
    ["zh",'创建一个 Google Docs 文档并显示链接。'],
    ["ja",'Google Docs の文書を作成してリンクを表示してください。'],
    ["ar",'أنشئ مستند Google Docs واعرض الرابط.'],
    ["ru",'Создай документ Google Docs с названием "English QA".'],
    ["en",'Create a Google Docs document with text "Тест".'],
    ["tr",'Create a Google Docs document and reply in Turkish.']
  ];
  const href="https://docs.google.com/document/d/qa-1/edit";
  const en="I created the Google Docs document and added its content.\n\n[Open document]("+href+")";
  for(const [lang,input] of samples){
    assert.equal(detectGoogleReplyLanguage(input),lang,input);
    if(lang==="ru"||lang==="en")continue;
    assert.equal(cloudProvider(input),"google");
    const receipt=localizeGoogleText(lang,en);
    assert.notEqual(receipt,en,lang);
    assert.ok(receipt.includes("("+href+")"),lang);
    assert.notEqual(localizeGoogleText(lang,"The result was not confirmed. Check your Google Docs documents before retrying."),"The result was not confirmed. Check your Google Docs documents before retrying.",lang);
  }
});


test("English append existing Google Docs uses the exact title and text, without model planning",async()=>{
  const previous=globalThis.fetch,calls=[];
  const prompt='Add the text "Document editing test completed" to the existing document "VELIA Google Verification Report"';
  try{
    assert.equal(cloudProvider(prompt),"google");
    globalThis.fetch=async(url,options)=>{
      if(url.endsWith("/verify"))return Response.json({ok:true,connection_id:"google-current"});
      if(url.endsWith("/tools"))return Response.json({ok:true,tools:[{name:"docs_append",description:"Append existing text"},{name:"docs_create",description:"Create"}]});
      assert.ok(url.endsWith("/call"));calls.push(JSON.parse(options.body));
      return Response.json({ok:true,isError:false,text:JSON.stringify({appended:true,document_id:"verified-doc"})});
    };
    const user={role:"user",content:prompt,requestId:"append-doc-test"};
    const answer=await runCloudAgent({provider:"google",model:"velia-flash",user,history:[user],signal:new AbortController().signal,progress:()=>{},persist:async()=>{},request:async()=>{throw Error("No planner required");}});
    assert.equal(calls.length,1);
    assert.equal(calls[0].name,"docs_append");
    assert.deepEqual(calls[0].arguments,{title:"VELIA Google Verification Report",text:"Document editing test completed"});
    assert.match(answer,/I added the text to the existing Google Docs document/);
    assert.ok(answer.includes("https://docs.google.com/document/d/verified-doc/edit"));
  }finally{globalThis.fetch=previous;}
});

const screenshotDocs='Find my Google Docs document named "VELIA Google Verification Report" and show its contents';
const screenshotSheets='Find my Google Sheets spreadsheet "VELIA Verification Budget" and calculate the total profit';
const screenshotCalendar='Check my availability in Google Calendar on December 17, 2026, between 10 AM and 6 PM';

async function screenshotGoogle(content,tools,answer){
  const prev=globalThis.fetch,calls=[];
  globalThis.fetch=async(url,options)=>{
    if(url.endsWith('/verify'))return Response.json({ok:true,connection_id:'google-screenshot-fixture'});
    if(url.endsWith('/tools'))return Response.json({ok:true,tools:tools.map(name=>({name,description:name,inputSchema:{type:'object'}}))});
    assert.ok(url.endsWith('/call'),url);
    const data=JSON.parse(options.body);calls.push(data);
    return Response.json({ok:true,isError:false,text:JSON.stringify(answer(data.name,data.arguments))});
  };
  try{
    assert.equal(cloudProvider(content),'google');
    const user={role:'user',content,requestId:'google-screenshot'};
    const result=await runCloudAgent({provider:'google',model:'velia-flash',user,history:[user],
      signal:new AbortController().signal,progress:()=>{},persist:async()=>{},
      request:async()=>{throw Error("These exact read-only requests must not call the model planner");}});
    assert.equal(user.connectionAttempted,undefined);
    return {result,calls};
  }finally{globalThis.fetch=prev;}
}

test('Sasha screenshot: named Google Docs direct exact search then read, English',async()=>{
  const mime='application/vnd.google-apps.document';
  const {result,calls}=await screenshotGoogle(screenshotDocs,['drive_search','drive_read','docs_create'],(name,args)=>{
    if(name==='drive_search'){
      assert.deepEqual(args,{query:'VELIA Google Verification Report',exact_document:true});
      return {files:[{id:'report-1',name:args.query,mimeType:mime}]};
    }
    assert.equal(name,'drive_read');assert.deepEqual(args,{file_id:'report-1'});
    return {file:{id:'report-1',name:'VELIA Google Verification Report',mimeType:mime},text:'Verified fixture text.'};
  });
  assert.match(result,/I read the document/);assert.match(result,/Verified fixture text/);assert.equal(calls.length,2);
});

test('Sasha screenshot: named Sheets total calculated from raw cells, no write',async()=>{
  const {result,calls}=await screenshotGoogle(screenshotSheets,['drive_search','sheets_read','sheets_write'],(name,args)=>{
    if(name==='drive_search')return{files:[{id:'budget-1',name:args.query,mimeType:'application/vnd.google-apps.spreadsheet'}]};
    assert.equal(name,'sheets_read');assert.deepEqual(args,{spreadsheet_id:'budget-1',range:'A:C',unformatted:true});
    return{range:"'Sheet 1'!A1:C1000",majorDimension:'ROWS',values:[['Project','Income','Expenses'],['Project A',1500,500],['Project B',2000,700]]};
  });
  assert.match(result,/Total profit: 2300/);assert.equal(calls.length,2);
});

test('named Sheets ambiguous match does not read arbitrary data',async()=>{
  const {result,calls}=await screenshotGoogle(screenshotSheets,['drive_search','sheets_read'],(name,args)=>{
    assert.equal(name,'drive_search');
    return {files:['id1','id2'].map(id=>({id,name:args.query,mimeType:'application/vnd.google-apps.spreadsheet'}))};
  });
  assert.match(result,/Several spreadsheets/);assert.equal(calls.length,1);
});

test('Sasha screenshot: Calendar direct availability validates full receipt',async()=>{
  const {directCalendarAvailability}=await import('../connections.mjs');
  assert.deepEqual(directCalendarAvailability(screenshotCalendar,'Europe/Istanbul'),{
    time_min:'2026-12-17T07:00:00.000Z',time_max:'2026-12-17T15:00:00.000Z',time_zone:'Europe/Istanbul'});
  assert.deepEqual(directCalendarAvailability(screenshotCalendar.replace('December 17','February 30'),'Europe/Istanbul'),{clarify:true});
  assert.deepEqual(directCalendarAvailability('Check my availability in Google Calendar on November 1, 2026 between 1:30 AM and 4 PM','America/New_York'),{clarify:true});
  for(const pass of [true,false]){
    const {result,calls}=await screenshotGoogle(screenshotCalendar,['calendar_freebusy'],(name,args)=>{
      assert.equal(name,'calendar_freebusy');
      return {...args,busy:[],truncated:!pass};
    });
    assert.match(result,pass?/No busy intervals.*10:00–18:00/:/did not confirm availability/);
    assert.equal(calls.length,1);
  }
});
