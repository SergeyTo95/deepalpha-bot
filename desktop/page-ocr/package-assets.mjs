import {copyFile,mkdir,writeFile,readFile} from 'node:fs/promises';
import {dirname,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
const base=dirname(fileURLToPath(import.meta.url));
const dest=resolve(process.argv[2]);await mkdir(dest,{recursive:true});
const dep=(path)=>resolve(base,'node_modules',path);
const files={
  'worker.min.js':'tesseract.js/dist/worker.min.js',
  'worker.min.js.LICENSE.txt':'tesseract.js/dist/worker.min.js.LICENSE.txt',
  'tesseract-core-lstm.wasm.js':'tesseract.js-core/tesseract-core-lstm.wasm.js',
  'tesseract-core-simd-lstm.wasm.js':'tesseract.js-core/tesseract-core-simd-lstm.wasm.js',
};
for(const lang of ['eng','rus','tur'])files[lang+'.traineddata.gz']='@tesseract.js-data/'+lang+'/4.0.0_best_int/'+lang+'.traineddata.gz';
await Promise.all(Object.entries(files).map(([name,src])=>copyFile(dep(src),resolve(dest,name))));
const licenses=await Promise.all(['tesseract.js/LICENSE.md','tesseract.js-core/LICENSE','tesseract.js/dist/worker.min.js.LICENSE.txt'].map(p=>readFile(dep(p),'utf8')));
const dataNotice=await readFile(resolve(base,'TRAINEDDATA-NOTICE.txt'),'utf8');
await writeFile(resolve(dest,'LICENSES.txt'),'Tesseract.js 6.0.1 and Tesseract.js-core 6.0.0\nhttps://github.com/naptha/tesseract.js\nhttps://github.com/naptha/tesseract.js-core\n\n'+licenses.join('\n\n')+'\n\n'+dataNotice);
