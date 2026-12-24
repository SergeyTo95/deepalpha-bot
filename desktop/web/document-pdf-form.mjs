const MAX_BYTES=8*1024*1024;
const MAX_FIELDS=60;
const MAX_CHARS=1000;
const invalidValue=/[\p{Cc}\p{Cf}]/u;
export async function openEditablePDF(file,signal,load=()=>import('/web/document-form-engine.mjs')) {
  if(file?.type!=='application/pdf'||file.size<6||file.size>MAX_BYTES||await file.slice(0,5).text()!=='%PDF-')throw Error('PDF only, maximum 8 MB.');
  signal?.throwIfAborted();
  const engine=await load();
  const pdf=await engine.PDFDocument.load(await file.arrayBuffer(),{updateMetadata:false});
  signal?.throwIfAborted();
  const form=pdf.getForm();
  if(form.hasXFA()) throw Error('XFA forms are not supported.');
  const list=form.getFields();
  if(list.some(field=>field instanceof engine.PDFSignature)||pdf.catalog.has(engine.PDFName.of('Perms')))throw Error('PDF with signature or certification fields is not edited.');
  if(list.length>MAX_FIELDS)throw Error('Too many fields (maximum 60).');
  const editable=[],unsupported=[];
  for(const field of list){
    const name=field.getName();
    if(name.length>180||invalidValue.test(name)||field.isReadOnly()){unsupported.push(name);continue;}
    if(field instanceof engine.PDFTextField&&!field.isRichFormatted()&&!field.isPassword()&&!field.isFileSelector()&&!field.isMultiline()){
      editable.push({name,type:'text',value:field.getText()??'',maxLength:Math.min(MAX_CHARS,field.getMaxLength()??MAX_CHARS)});
    }else if(field instanceof engine.PDFCheckBox){editable.push({name,type:'checkbox',value:field.isChecked()});}
    else if(field instanceof engine.PDFDropdown&&!field.isMultiselect()&&!field.isEditable()&&field.getOptions().length<=60){
      editable.push({name,type:'select',value:field.getSelected()[0]||'',options:field.getOptions()});
    }else unsupported.push(name);
  }
  return {editable,unsupported,async save(changes,signal,fetchFont=()=>fetch('/web/document-form-font.ttf',{credentials:'omit',cache:'force-cache'}).then(r=>{if(!r.ok)throw Error('Local font unavailable.');return r.arrayBuffer();})){
    // Never trust arbitrary field names, never overwrite an unmodified value.
    signal?.throwIfAborted();
    const modified=[];
    for(const [name,value] of Object.entries(changes)){
      const info=editable.find(i=>i.name===name);
      if(!info)throw Error('Field not editable.');
      if(info.value===value)continue;
      if(info.type==='checkbox'&&typeof value!=='boolean')throw Error('Invalid checkbox.');
      if(info.type==='select'&&(typeof value!=='string'||!info.options.includes(value)))throw Error('Select a listed option.');
      if(info.type==='text'&&(typeof value!=='string'||value.length>info.maxLength||invalidValue.test(value)))throw Error('Unsupported field text.');
      modified.push([info,value]);
    }
    if(!modified.length)throw Error('No changed fields.');
    const copy=await engine.PDFDocument.load(await file.arrayBuffer(),{updateMetadata:false});
    const copyForm=copy.getForm();
    let font;
    if(modified.some(([i])=>i.type!=='checkbox')){
      copy.registerFontkit(engine.fontkit);
      font=await copy.embedFont(await fetchFont(),{subset:true});
      signal?.throwIfAborted();
      const supported=new Set(font.getCharacterSet());
      for(const [info,value] of modified)if(info.type!=='checkbox'&&Array.from(value).some(c=>!supported.has(c.codePointAt(0))))throw Error('Some characters are not available in the embedded font; original remains unchanged.');
    }
    // Rebuild from the original on every export attempt to avoid dirty state on errors.
    for(const [info,value] of modified){
      const field=copyForm.getField(info.name);
      if(info.type==='text'){field.setText(value);field.updateAppearances(font);}
      else if(info.type==='checkbox'){value?field.check():field.uncheck();field.updateAppearances();}
      else {field.select(value);field.updateAppearances(font);}
    }
    signal?.throwIfAborted();
    const bytes=await copy.save({updateFieldAppearances:false});
    signal?.throwIfAborted();
    if(bytes.length>MAX_BYTES*2)throw Error('Edited PDF is too large.');
    return bytes;
  }};
}
