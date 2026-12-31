import { test } from 'node:test';
import assert from 'node:assert/strict';
import { money, toKobo, nextDay, range } from '../src/utils/capture.js';

test('decimal input and exact display', () => {
    assert.equal(toKobo('1500.05'), 150005);
    assert.equal(toKobo('0.1'), 10);
    assert.equal(toKobo('0.29'), 29);
    assert.equal(money(150005), '₦1,500.05');
    for (const input of ['0','0.001','-10','1e5','NaN','90071992547409.92']) {
        assert.equal(toKobo(input), null);
    }
});

test('review windows end on the selected day', () => {
    assert.deepEqual(range('2027-01-01', 'Week'), { start_date: '2026-12-28', end_date: '2027-01-01' });
    assert.equal(range('2028-02-29', 'Month').start_date, '2028-02-01');
    assert.equal(range('2028-12-31', 'Year').start_date, '2028-01-01');
    assert.equal(nextDay('2028-02-28'), '2028-02-29');
});
