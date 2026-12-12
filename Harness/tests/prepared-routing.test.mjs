import test from 'node:test';
import assert from 'node:assert/strict';
import {needsStudioSenderSetup} from '../studio/src/preparedRouting.js';
test('native and queue shelves do not initialize desktop permissions',()=>{
 for(const items of [null,[],[{transport:'bambu_native'}],[{transport:'bambu_native'},{transport:'bambuddy_queue'}],[{transport:'unknown'}]])assert.equal(needsStudioSenderSetup(items),false);
});
test('mixed shelf keeps Studio setup only for explicit Studio jobs',()=>{
 assert.equal(needsStudioSenderSetup([{transport:'bambu_native'},{transport:'bambu_studio'}]),true);
});
