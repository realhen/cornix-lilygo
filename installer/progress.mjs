// Monotonic time keeps transfer estimates independent of wall-clock changes.
const clock=ms=>{
  const seconds=Math.floor(ms/1000);
  return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');
};
const amount=bytes=>bytes<1048576?(bytes/1024)+' KiB':(bytes/1048576).toFixed(2)+' MiB';

export function trackRead(total) {
  const $=id=>document.getElementById(id);
  const start=performance.now();
  let received=0,last=start;
  function paint(failed=false) {
    const now=performance.now(),elapsed=now-start,quiet=now-last;
    const stalled=quiet>=5000,rate=elapsed>0?received*1000/elapsed:0;
    const fraction=received/total;
    $('progress').value=fraction;
    $('amount').textContent=Math.floor(fraction*1000)/10+'% · '+amount(received)+' / '+amount(total);
    $('speed').textContent=rate?Math.round(rate/1024)+' KiB/s avg':'';
    let timing='Elapsed '+clock(elapsed);
    if(!failed && !stalled && elapsed>=1000 && rate && received<total)
      timing+=' · ~'+clock(Math.ceil((total-received)/rate)*1000)+' left this pass';
    $('elapsed').textContent=timing;
    $('activity').classList.toggle('warn',failed || stalled);
    const age=Math.floor(quiet/1000)+'s';
    $('activity').textContent=failed?
      (received?'Last packet '+age+' before stop':'No packet received'):
      stalled?'Waiting for USB · '+age+' without a packet':
      !received?'Waiting for first packet':received===total?'Checking final block…':'Last packet '+age+' ago';
  }
  $('metrics').hidden=false;
  paint();
  const timer=setInterval(paint,250);
  return {
    packet(count) {received=count;last=performance.now();},
    finish(ok) {
      clearInterval(timer);
      if(ok)$('metrics').hidden=true;
      else paint(true);
    }
  };
}
