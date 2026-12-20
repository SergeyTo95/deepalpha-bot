import test from 'node:test';
import assert from 'node:assert/strict';
import {companyTodayAction} from '../company.mjs';

test('company today prioritizes decisions, overdue work, and then today over onboarding',()=>{
 const base={manages:true,next:{id:'invite'},today:3,late:2,decisions:1};
 assert.equal(companyTodayAction(base),'decisions');
 assert.equal(companyTodayAction({...base,decisions:0}),'late');
 assert.equal(companyTodayAction({...base,decisions:0,late:0}),'today');
 assert.equal(companyTodayAction({manages:true,next:base.next}),'setup');
 assert.equal(companyTodayAction({manages:true}),'assign');
});

test('company today sends employees to their own work and never offers writes to observers',()=>{
 assert.equal(companyTodayAction({workday:true,priority:2,next:{id:'record'}}),'workday');
 assert.equal(companyTodayAction({workday:true}),'workday');
 assert.equal(companyTodayAction({workday:true,next:{id:'record'}}),'setup');
 assert.equal(companyTodayAction({today:8,decisions:3}),'overview');
});
