const fs = require('fs');
const { lja } = require('@eatonfyi/ljarchive');

const files = [
  '../LJ sources/LJ Archive/paladincub21 041810.lja',
  '../LJ sources/LiveJournal Archive/_ljarchive paladincub21/archive.lja'
];

for (const f of files) {
  console.log('=== ' + f + ' ===');
  try {
    const buf = fs.readFileSync(f);
    const journal = lja.parse(buf);
    console.log('events:', journal.events.length, 'comments:', journal.comments.length, 'users:', journal.users.length);
    const jlelliottComments = journal.comments.filter(c => (c.userName || '').toLowerCase() === 'jlelliott');
    console.log('jlelliott comments found:', jlelliottComments.length);
    fs.writeFileSync('/tmp/parsed_' + f.replace(/[^a-z0-9]/gi, '_') + '.json', JSON.stringify(journal, null, 2));
  } catch (e) {
    console.log('ERROR:', e.message);
  }
}
