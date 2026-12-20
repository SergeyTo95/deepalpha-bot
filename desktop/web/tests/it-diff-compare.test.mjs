import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readGitDiff,compareGitDiffs} from '../it-diff-compare.mjs';
const patch=(path,after='new')=>'diff --git a/'+path+' b/'+path+'\n--- a/'+path+'\n+++ b/'+path+'\n@@ -1 +1 @@\n-old\n+'+after+'\n';
test('keeps file statistics and detects shared paths across five variants',()=>{
 const out=compareGitDiffs([patch('src/main.js'),patch('src/other.js'),patch('src/main.js','third'),patch('doc/id'),patch('doc/id','fifth')]);
 assert.deepEqual(out.overlaps,[{path:'doc/id',variants:[4,5]},{path:'src/main.js',variants:[1,3]}]);
 assert.equal(out.variants[0].added,1);assert.equal(out.variants[0].removed,1);
 assert.equal(out.variants[0].files[0].old,'src/main.js');
});
test('rename footprint marks both names and binary patch is not counted as text',()=>{
 const rename='diff --git "a/old file.md" "b/new file.md"\nsimilarity index 100%\nrename from old file.md\nrename to new file.md\n';
 const binary='diff --git a/photo.bin b/photo.bin\nBinary files a/photo.bin and b/photo.bin differ\n';
 const out=compareGitDiffs([rename+binary,patch('old file.md'.replace(' ', '-'))]);
 assert.deepEqual(out.variants[0].paths,['old file.md','new file.md','photo.bin']);
 assert.equal(out.variants[0].binary,1);assert.equal(out.variants[0].added,0);
});
test('truncated, ambiguous, overflowing and unexpected files do not give partial success',()=>{
 for(const invalid of ['hello','diff --git a/x b/x\\n','diff --git a/../file b/file\n',patch('a').replace('+new\n',''),patch('a')+patch('a'),'x'.repeat(262145)])
  assert.throws(()=>readGitDiff(invalid));
 assert.throws(()=>compareGitDiffs([patch('a')]));
 assert.throws(()=>compareGitDiffs(Array(6).fill(patch('a'))));
});
test('hunk counts are exact even when added/removed text starts with plus/minus',()=>{
 const data='diff --git a/a b/a\r\n--- a/a\r\n+++ b/a\r\n@@ -1,2 +1,3 @@\r\n same\r\n--- removed\r\n+++ added\r\n+extra\r\n';
 assert.equal(readGitDiff(data).added,2);
 assert.equal(readGitDiff(data).removed,1);
});
