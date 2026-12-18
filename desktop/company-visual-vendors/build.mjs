import {build} from 'esbuild';
import {readdir,readFile,mkdir,writeFile} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {gzipSync} from 'node:zlib';

const outdir=resolve(process.argv[2] || 'dist');
const names=['viz-infographic','viz-graph','viz-charts'];
await mkdir(outdir,{recursive:true});
// Infographic eagerly registers six upstream CDN stylesheets. Bundle only
// system font support; no visitor should contact those hosts, even if CSP
// already blocks them. Fail closed if a dependency update moves this module.
let skippedRemoteFontRegistry=false;
const localFonts={
  name:'velia-system-fonts-only',
  setup(build){
    build.onLoad({filter:/[/]infographic[/]esm[/]renderer[/]fonts[/]built-in[.]js$/},async ({path})=>{
      const upstream=await readFile(path,'utf8');
      if(!upstream.includes('export const BUILT_IN_FONTS = [')||
         !upstream.includes('https://assets.antv.antgroup.com'))throw new Error('Unexpected remote-font registry');
      skippedRemoteFontRegistry=true;
      return {contents:'export const BUILT_IN_FONTS = [];',loader:'js'};
    });
  },
};
await build({
  entryPoints:names.map(name=>'src/'+name+'.mjs'),outdir,bundle:true,minify:true,target:'es2022',
  platform:'browser',format:'esm',charset:'utf8',outExtension:{'.js':'.mjs'},
  external:['/web/*'],define:{'process.env.NODE_ENV':'"production"'},
  legalComments:'eof',plugins:[localFonts],
});
if(!skippedRemoteFontRegistry)throw new Error('Could not disable AntV remote font registry');
const lock=JSON.parse(await readFile('package-lock.json','utf8'));
const notices=[];
const manifestOnly=new Map([
  ['@antv/algorithm@0.1.26','https://github.com/antvis/algorithm/tree/58b99ab9c937b8ec3e5e99b57624ad5a007682e5'],
  ['@antv/util@2.0.17','https://github.com/antvis/util'],
  ['@antv/event-emitter@0.1.3','https://github.com/antvis/event-emitter/tree/f46ff7712f332ef1c8b7601eb88b5784ad4edaa1'],
  ['@antv/g-lite@2.7.3','https://github.com/antvis/g/tree/master/packages/g-lite'],
  ['measury@0.1.5','https://github.com/Aarebecca/measury/tree/07e1c9b348bfb8f07c3564bf347a140d73ccd209'],
]);
for(const [dir,pkg] of Object.entries(lock.packages)){
  if(!dir||pkg.dev||!dir.startsWith('node_modules/'))continue;
  let files;
  try{files=await readdir(dir);}catch(e){if(pkg.optional&&e.code==='ENOENT')continue;throw e;}
  const key=dir.slice(dir.lastIndexOf('node_modules/')+'node_modules/'.length);
  const licenses=files.filter(n=>/^(LICENSE|LICENCE|COPYING|NOTICE)([._-]|$)/i.test(n));
  if(!licenses.length){
    const exact=key+'@'+pkg.version;
    const provenance=manifestOnly.get(exact);
    const manifest=JSON.parse(await readFile(join(dir,'package.json'),'utf8'));
    if(!provenance||!['MIT','ISC'].includes(manifest.license))
      throw new Error('Missing upstream license: '+exact);
    notices.push([
      exact+' — '+manifest.license+' (published npm manifest SPDX declaration)',
      'The pinned upstream npm tarball contains no standalone LICENSE or NOTICE.',
      'Package: https://www.npmjs.com/package/'+key+'/v/'+pkg.version,
      'Upstream: '+provenance,
      typeof manifest.author==='string'&&manifest.author?'Published author: '+manifest.author:'',
    ].filter(Boolean).join('\n'));
  }
  for(const name of licenses){
    const raw=await readFile(join(dir,name),'utf8');
    notices.push(key+'@'+pkg.version+' '+name+'\n'+raw);
  }
}
await writeFile(join(outdir,'viz-antv-LICENSES.txt'),notices.join('\n\n---\n\n'));
for(const name of names){
  const path=join(outdir,name+'.mjs');
  await writeFile(path+'.gz',gzipSync(await readFile(path),{level:9}));
}
