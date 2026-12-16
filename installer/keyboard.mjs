// Selection affects only the two private UF2s. The receiver app is common.
import {check,halfImage,sha} from './core.mjs';

export async function keyboardImage(release,profiles,board,id,side) {
  check(board && (side===0 || side===1),'Choose a keyboard and side.');
  const name=side?'right':'left';
  let template=release[name];
  if(board.name!=='cornix'){
    const {offset,size,sha256}=board[name];
    check(Number.isSafeInteger(offset) && offset>=0 && size>0 && offset+size<=profiles.length,
      'Invalid keyboard image range.');
    template=profiles.subarray(offset,offset+size);
    check(await sha(template)===sha256,'Profile verification failed.');
  }
  return halfImage(template,id,side);
}
