// Run only the pinned source excerpts supplied by the offline verifier.
const assert = require('node:assert/strict');
const vm = require('node:vm');
const [helper, button] = JSON.parse(require('node:fs').readFileSync(0,'utf8'));
async function check(reject) {
  const writes = [], notices = [];
  const context = {
    btn: (label, click) => ({label, click}),
    exclude: {value: 'no brass'},
    notice: msg => notices.push(msg),
    navigator: {clipboard: {writeText: async text => {
      writes.push(text);
      if (reject) throw Error('denied');
    }}}
  };
  const control = vm.runInNewContext(helper + '\n' + button, context);
  assert.equal(control.label, 'Copy exclusions');
  if (reject) await assert.rejects(control.click(), /denied/);
  else await control.click();
  assert.deepEqual(writes, ['no brass']);
  assert.deepEqual(notices, reject ? [] : ['Exclude copied']);
  return {reject,writes,notices};
}
Promise.all([check(false),check(true)]).then(rows => console.log(JSON.stringify(rows)));
