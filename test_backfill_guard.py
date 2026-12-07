# -*- coding: utf-8 -*-
"""backfill_guard 的单元测试：只改目标字段、拒绝泄漏、备份/清单/审计、丢失审计。"""
import io
import json
import os
import shutil
import tempfile
import unittest

from coordination import backfill_guard as G


def _write(fp, obj):
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    with io.open(fp, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def _read(fp):
    return json.load(io.open(fp, encoding='utf-8'))


class GuardApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='bguard-')
        self.out = os.path.join(self.tmp, 'out')
        self.bk = os.path.join(self.tmp, 'backups')
        self.doc_dir = os.path.join(self.out, 'd1')
        self.meta = {'doc': 'd1', 'title': {'value': 'T'}, 'journal': None,
                     'affiliations': ['A'], 'keywords': ['k']}
        _write(os.path.join(self.doc_dir, 'metadata.json'), self.meta)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_apply_only_target_field(self):
        res = G.apply_field('d1', 'journal', {'value': '地質学雑誌'}, 'T-TEST',
                            out_root=self.out, apply=True, backup_root=self.bk)
        self.assertEqual(res['status'], 'applied')
        m = _read(os.path.join(self.doc_dir, 'metadata.json'))
        self.assertEqual(m['journal'], {'value': '地質学雑誌'})
        self.assertEqual(m['affiliations'], ['A'])
        self.assertEqual(m['keywords'], ['k'])
        a = _read(os.path.join(self.bk, 'A', 'd1', 'metadata.json'))
        self.assertIsNone(a['journal'])
        self.assertTrue(os.path.isfile(os.path.join(self.bk, 'B', 'd1', 'metadata.json')))
        self.assertTrue(os.path.isfile(os.path.join(self.bk, 'MANIFEST.json')))
        self.assertTrue(os.path.isfile(os.path.join(self.bk, 'AUDIT.jsonl')))
        self.assertTrue(os.path.isfile(os.path.join(self.bk, 'RESTORE.md')))
        self.assertTrue(G.verify_manifest('T-TEST', backup_root=self.bk)['ok'])

    def test_dry_run_does_not_write(self):
        res = G.apply_field('d1', 'journal', 'X', 'T-TEST', out_root=self.out, apply=False,
                            backup_root=self.bk)
        self.assertEqual(res['status'], 'would-apply')
        self.assertIsNone(_read(os.path.join(self.doc_dir, 'metadata.json'))['journal'])
        self.assertFalse(os.path.isdir(self.bk))

    def test_unchanged(self):
        res = G.apply_field('d1', 'affiliations', ['A'], 'T-TEST', out_root=self.out,
                            apply=True, backup_root=self.bk)
        self.assertEqual(res['status'], 'unchanged')

    def test_missing_doc(self):
        self.assertEqual(G.apply_field('nope', 'journal', 'X', 'T', out_root=self.out)['status'],
                         'missing')

    def test_assert_only_field_raises(self):
        before = {'a': 1, 'b': 2}
        after = {'a': 1, 'b': 3}
        with self.assertRaises(G.FieldLeakError):
            G.assert_only_field(before, after, 'a')
        self.assertTrue(G.assert_only_field(before, {'a': 9, 'b': 2}, 'a'))

    def test_manifest_merge_keeps_previous_docs(self):
        d2 = os.path.join(self.out, 'd2')
        _write(os.path.join(d2, 'metadata.json'), {'doc': 'd2', 'journal': None})
        G.apply_field('d1', 'journal', 'J1', 'T-TEST', out_root=self.out, apply=True,
                      backup_root=self.bk)
        G.apply_field('d2', 'journal', 'J2', 'T-TEST', out_root=self.out, apply=True,
                      backup_root=self.bk)
        man = _read(os.path.join(self.bk, 'MANIFEST.json'))
        self.assertEqual(man['applied'], 2)
        self.assertEqual({x['doc'] for x in man['docs']}, {'d1', 'd2'})


class LossAuditTest(unittest.TestCase):
    def test_detects_field_drop(self):
        tmp = tempfile.mkdtemp(prefix='bguard-loss-')
        try:
            bk = os.path.join(tmp, 'backups', 'T-OLD')
            _write(os.path.join(bk, 'A', 'd1', 'metadata.json'),
                   {'doc': 'd1', 'journal': {'value': 'J'}, 'title': 'T'})
            _write(os.path.join(bk, 'B', 'd1', 'metadata.json'),
                   {'doc': 'd1', 'journal': None, 'title': 'T'})
            rep = G.loss_audit(backups_root=os.path.join(tmp, 'backups'),
                               out_root=os.path.join(tmp, 'out'))
            self.assertEqual(rep['losses'], 1)
            self.assertEqual(rep['by_task']['T-OLD']['journal'], 1)
            self.assertEqual(rep['details'][0]['field'], 'journal')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
