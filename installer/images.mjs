// Node only. Read the public esbuild binary literals without executing the bundle.
// Ignore unrelated literals and require the exact length and digest for each image.
import {readFileSync as read} from 'node:fs';
import {createHash} from 'node:crypto';

export function bundledImages(dir) {
  const manifest=JSON.parse(read(dir+'/manifest.json'));
  const literals=read(dir+'/installer.js','utf8').split('"');
  function image(name) {
    const {size,sha256}=manifest[name];
    for(const literal of literals) {
      if(literal.length!==4*Math.ceil(size/3))continue;
      const bytes=Buffer.from(literal,'base64');
      if(bytes.length===size && createHash('sha256').update(bytes).digest('hex')===sha256)return bytes;
    }
    throw Error('Missing or corrupt published '+name+' image');
  }
  return {manifest,image};
}
