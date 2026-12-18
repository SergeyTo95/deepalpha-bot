import {build} from 'esbuild';
import {cp, mkdir, readFile, writeFile, readdir} from 'node:fs/promises';
import {dirname, join, resolve} from 'node:path';
const cwd=dirname(new URL(import.meta.url).pathname);
const out=resolve(process.argv[2]||'dist');
await mkdir(out,{recursive:true});
const pkgDir=join(cwd,'node_modules','@excalidraw','excalidraw');
const fonts=join(pkgDir,'dist','prod','fonts');
// Do not ship an optional Mermaid interpreter on the hand-drawn board.
const isolatedBoard={
  name:'isolate-excalidraw',
  setup(b){
    b.onResolve({filter:/^@excalidraw\/mermaid-to-excalidraw$/},()=>({path:'disabled-mermaid',namespace:'velia-offline'}));
    b.onLoad({filter:/.*/,namespace:'velia-offline'},()=>({contents:'export async function parseMermaidToExcalidraw(){throw new Error("Mermaid import is disabled")}'}));
    // Reuse the self-hosted font base even on fallback; fail if vendor changes shape.
    let patched=false;
    b.onLoad({filter:/chunk-K2UTITRG\.js$/},async ({path})=>{
      if(!path.startsWith(pkgDir))return;
      const js=await readFile(path,'utf8');
      const marker=/(?<=P\(jn,"ASSETS_FALLBACK_URL",)`https:\/\/esm\.sh\/[^\r\n]{1,255}?\/dist\/prod\/`(?=\);)/;
      if(!marker.test(js))throw Error('Excalidraw asset fallback changed; review network policy');
      const SVGStyle='.setAttribute("style","white-space: pre;")';
      if(!js.includes(SVGStyle))throw Error('SVG text style changed; review CSP compatibility');
      const liberation='"./fonts/Liberation/LiberationSans-Regular.woff2"';
      if(!js.includes(liberation))throw Error('Liberation font path changed; review font licensing');
      const contents=js.replace(marker,'window.EXCALIDRAW_ASSET_PATH').replace(liberation,'Wn').replace(SVGStyle,
        '.setAttributeNS("http://www.w3.org/XML/1998/namespace","xml:space","preserve")');
      patched=true;return {contents,resolveDir:dirname(path)};
    });
    b.onEnd(result=>{if(!patched&&!result.errors.length)throw Error('Excalidraw fallback isolation did not run');});
  },
};
const all=[];
for(const name of ['flow','board']){
  const result=await build({
    absWorkingDir:cwd,outdir:out,entryPoints:{['viz-'+name]:'src/'+name+'.mjs'},
    bundle:true,format:'esm',platform:'browser',target:['chrome100','safari16'],
    minify:true,splitting:name==='board',chunkNames:'viz-board-chunk-[hash]',
    loader:{'.woff2':'file'},assetNames:'viz-font-[name]-[hash]',
    conditions:['production'],define:{'process.env.NODE_ENV':'"production"'},
    outExtension:{'.js':'.mjs'},legalComments:'linked',metafile:true,
    plugins:name==='board'?[isolatedBoard]:[],
  });
  all.push(result.metafile);
}
for(const family of ['Assistant','Cascadia','ComicShanns','Excalifont','Lilita','Nunito','Virgil','Xiaolai']){
  await cp(join(fonts,family),join(out,'fonts',family),{recursive:true});
}
const noticeDir=join(cwd,'notices');
await cp(noticeDir,join(out,'editor-notices'),{recursive:true});
const dirs=new Set();
for(const mf of all)for(const n of Object.keys(mf.inputs)){
  const m=/^(.*node_modules\/(?:@[^/]+\/)?[^/]+)(?:\/|$)/.exec(n);
  if(m)dirs.add(m[1]);
}
const lines=['Build notices for VELIA Company local browser editors.','Fonts are bundled as separate files, see editor-notices/.','Unchanged licenses in the npm dependency tree below.'];
for(const dir of [...dirs].sort()){
  const full=join(cwd,dir), pkg=JSON.parse(await readFile(join(full,'package.json'),'utf8'));
  lines.push('\n'+'== '+pkg.name+' '+pkg.version+' ('+(pkg.license||'see text')+') ==');
  const licenseFiles=(await readdir(full)).filter(x=>/^(licen[cs]e|copying|notice)([._-]\w+)?$/i.test(x));
  for(const n of licenseFiles)lines.push(await readFile(join(full,n),'utf8'));
}
await writeFile(join(out,'VELIA-EDITOR-NOTICES.txt'),lines.join('\n'));
