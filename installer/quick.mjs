// Quick sessions own only the regions actually read. A sparse read must never
// be accepted by the full backup, recovery or migration paths.
import {APP,ID,META,SECTOR,SLOTS,STORE,TABLE,align,apply,check,equal,espSize,
  selected,sha,updatePlan,validateIdentity,verifyBootloader} from './core.mjs';

const SLOT_SIZE=SLOTS[1]-SLOTS[0];
const changed='Receiver changed. Disconnect and start again.';

async function readApp(read,at,hint) {
  // Start with the release's padded size. Fetch additional sectors only if
  // the installed image has longer segments. Never cross a slot boundary.
  const app=new Uint8Array(SLOT_SIZE);
  let loaded=0;
  async function ensure(end) {
    if(end<=loaded)return;
    const next=align(end);
    check(next<=SLOT_SIZE,'Application exceeds slot.');
    app.set(await read('Checking installed firmware',at+loaded,next-loaded),loaded);
    loaded=next;
  }
  await ensure(hint);
  const length=await espSize(app,ensure);
  return app.slice(0,length);
}

// The returned operation is bound to this serial session and is single-use.
// The caller supplies a progress-aware reader for the same device.
export async function checkQuick(device,mac,release,reader) {
  async function read(label,at,size) {
    const data=await reader(label,at,size);
    check(data.length===size,'Incomplete receiver read.');
    return data;
  }
  async function guards() {
    const head=await read('Checking bootloader and partitions',0,APP);
    await verifyBootloader(head);
    check(equal(head.subarray(TABLE,TABLE+3072),release.table) &&
      head.subarray(TABLE+3072,TABLE+SECTOR).every(b=>b===255),
      'Quick update requires the two-slot layout. Choose Full backup for migration or recovery.');
    const records=await read('Checking boot selection',META,2*SECTOR);
    const active=selected(records);
    check(!active.trial,'Trial pending. Boot normally and let USB connect before updating.');
    check(SLOTS.includes(active.at),'No confirmed update slot. Choose Full backup.');
    const id=await read('Checking receiver identity',ID,SECTOR);
    validateIdentity(id);
    const settings=await read('Checking saved settings',STORE,0x10000);
    check(await device.mac()===mac,changed);
    return {head,records,id,settings,active};
  }

  const initial=await guards();
  const {active}=initial;
  const app=await readApp(read,active.at,release.app.length);
  check(release.known.includes(await sha(app)),'Unknown installed firmware. Choose Full backup for recovery.');
  check(await device.mac()===mac,changed);
  if(equal(app,release.app))return {current:true};

  const [stage,activate]=updatePlan(active,release);
  const target=active.seq%2;
  check(stage[0]===SLOTS[target] && stage[0]!==active.at && activate[0]===META+target*SECTOR,
    'Unsafe trial destination.');
  const recheck=async()=>{
    const fallback=await read('Verifying fallback firmware',active.at,align(app.length));
    check(equal(app,fallback.subarray(0,app.length)),changed);
    const current=await guards();
    for(const key of ['head','records','id','settings'])check(equal(initial[key],current[key]),changed);
  };
  let used=false;
  return {
    current:false,
    async install(progress) {
      check(!used,'Start a new quick check.');
      used=true;
      // The user may have paused at the confirmation dialog.
      await recheck();
      const verify=(at,n)=>read('Verifying written data',at,n);
      await apply(device,[stage],mac,progress,verify);
      // Prove the fallback is still intact before making the new slot bootable.
      await recheck();
      await apply(device,[activate],mac,progress,verify);
      const expected=initial.records.slice();
      expected.set(activate[1],target*SECTOR);
      const last=await read('Verifying trial selection',META,2*SECTOR);
      check(equal(last,expected) && selected(last).at===stage[0] && await device.mac()===mac,
        'Could not verify the trial selection.');
    }
  };
}
