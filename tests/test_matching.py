import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from matching import artist_forms, same_artist, strip_title_description
from sync import build_library, match_track

ALIASES = json.loads((ROOT / 'config/aliases.json').read_text(encoding='utf-8'))


def match(title, artist, tj_title, tj_artist):
    return match_track({'title': title, 'artists': [artist]}, [
        {'title': tj_title, 'artist': tj_artist, 'number': '12345'}
    ], ALIASES)


class TitleDescriptionTests(unittest.TestCase):
    def test_work_annotations_match_without_changing_display_title(self):
        examples = [
            ('Golden', 'HUNTR/X', 'Golden(KPop Demon Hunters OST)', 'HUNTR/X'),
            ('Surges', 'Orangestar', "Surges(大塚製薬 'カロリーメイト' CM)", 'Orangestar(Feat.夏背,ルワン)'),
            ('あぶく', 'ヨルシカ', "あぶく(TVアニメ 'LIAR GAME' OP)", 'ヨルシカ'),
            ('Insane', 'Black Gryph0n', 'INSANE(A Hazbin Hotel Song)', 'Black Gryph0n,Baasik'),
            ('The Other Side', 'Hugh Jackman', 'The Other Side(위대한쇼맨OST)', 'Hugh Jackman,Zac Efron'),
            ('RISE', 'League of Legends', 'RISE(Worlds 2018 - League of Legends)', 'League of Legends(Feat.Mako)'),
            ('RAIN', 'SEKAI NO OWARI', "RAIN(映画'メアリと魔女の花' 主題歌)", 'SEKAI NO OWARI'),
        ]
        for example in examples:
            with self.subTest(title=example[0]):
                self.assertEqual(match(*example)['status'], 'matched')

    def test_spotify_and_tj_can_both_have_descriptions(self):
        self.assertEqual(match('Golden - From "KPop Demon Hunters"', 'HUNTR/X', 'Golden [KPop Demon Hunters OST]', 'HUNTR/X')['status'], 'matched')
        self.assertEqual(strip_title_description('あぶく（TVアニメ OP）'), 'あぶく')

    def test_versions_are_not_discarded(self):
        for suffix in [' (Live)', ' - Live', ' (Remix)', ' (Japanese Ver.)', ' (Radio Edit)', ' - From THE FIRST TAKE', ' (OST Live)', ' (Instrumental)', ' (Acoustic)', ' (Cover)', ' (日本語版)', ' (영어 버전)']:
            with self.subTest(suffix=suffix):
                self.assertEqual(match('Song', 'Artist', 'Song' + suffix, 'Artist')['status'], 'review')
                self.assertEqual(match('Song' + suffix, 'Artist', 'Song', 'Artist')['numbers'], [])

    def test_meaningful_parentheses_are_preserved(self):
        self.assertEqual(strip_title_description('I (Really) Love You'), 'I (Really) Love You')
        self.assertEqual(strip_title_description('Escape (The Pina Colada Song)'), 'Escape (The Pina Colada Song)')

    def test_description_rules_can_be_configured(self):
        self.assertEqual(strip_title_description('Song (custom note)', {'description_pattern': 'custom note'}), 'Song')
        self.assertEqual(strip_title_description('Song (custom note)', {'description_pattern': 'custom note', 'version_pattern': 'custom'}), 'Song (custom note)')

    def test_different_artist_is_excluded_even_with_same_title(self):
        self.assertEqual(match('HOWL', 'Ayumu Imazu', 'Howl', '츄(Chuu)')['status'], 'unmatched')
        self.assertEqual(match('たばこ', 'DAZBEE', 'たばこ', 'コレサワ')['candidates'], [])

    def test_two_matching_tj_numbers_still_need_review(self):
        candidates = [
            {'title': 'Golden(OST)', 'artist': 'HUNTR/X', 'number': '11111'},
            {'title': 'Golden', 'artist': 'HUNTR/X', 'number': '22222'},
            {'title': 'Golden', 'artist': 'Other artist', 'number': '33333'},
        ]
        result = match_track({'title': 'Golden', 'artists': ['HUNTR/X']}, candidates, ALIASES)
        self.assertEqual(result['status'], 'review')
        self.assertEqual({c['number'] for c in result['candidates']}, {'11111', '22222'})

    def test_title_cleanup_is_used_for_search_too(self):
        urls = []
        def request(url, **kwargs):
            if '/me/tracks?' in url:
                return {'total': 1, 'next': None, 'items': [{'track': {'id': 'test', 'name': 'Golden - From "Film"', 'artists': [{'name': 'HUNTR/X'}]}}]}
            urls.append(url)
            return [{'brand': 'tj', 'no': '88040', 'title': 'Golden(Film OST)', 'singer': 'HUNTR/X'}]
        config = {'spotify_api_base': 'https://example.test', 'karaoke_search_url': 'https://tj.test/{title}', 'request_timeout_seconds': 10}
        track = build_library(config, 'test', ALIASES, {}, request)['tracks'][0]
        self.assertEqual(urls, ['https://tj.test/Golden'])
        self.assertEqual(track['title'], 'Golden - From "Film"')
        self.assertEqual(track['numbers'], ['88040'])


class JapaneseArtistTests(unittest.TestCase):
    def test_kana_and_romanized_artists_match_both_directions(self):
        for latin, kana in [('Mafumafu', 'まふまふ'), ('Hitorie', 'ヒトリエ'), ('natori', 'なとり'), ('Toa', 'とあ'), ('Aimyon', 'あいみょん'), ('Jin', 'じん'), ('Yorushika', 'ヨルシカ'), ('Yorusika', 'よるしか'), ('Koresawa', 'ｺﾚｻﾜ'), ('Shinichi', 'しんいち')]:
            with self.subTest(artist=latin):
                self.assertTrue(same_artist([latin], kana, []))
                self.assertTrue(same_artist([kana], latin, []))

    def test_primary_kana_credit_with_featured_artist(self):
        self.assertEqual(match('ツギハギスタッカート', 'Toa', 'ツギハギスタッカート', 'とあ(Feat.初音ミク)')['status'], 'matched')
        self.assertTrue(same_artist(['Jin'], 'じん(自然の敵P)(Feat.初音ミク)', []))

    def test_known_kanji_and_stage_names_use_aliases(self):
        for latin, japanese in [('Kenshi Yonezu', '米津玄師'), ('ZUTOMAYO', 'ずっと真夜中でいいのに。'), ('Sanghee', 'さんひ'), ('Yuuri', '優里'), ('Hoshimachi Suisei', '星街すいせい')]:
            with self.subTest(artist=latin):
                self.assertTrue(same_artist([latin], japanese, ALIASES['artists']))
        self.assertFalse(same_artist(['Yuuri'], '優里', []))

    def test_existing_bilingual_credits_remain_matched(self):
        for spotify, tj in [('HeMeets', '히미츠(HeMeets)'), ('D-Hack', '디핵(D-Hack),PATEKO'), ('ZICO', '지코,Lilas')]:
            with self.subTest(artist=spotify):
                self.assertTrue(same_artist([spotify], tj, ALIASES['artists']))

    def test_unrelated_artists_and_substrings_never_match(self):
        self.assertFalse(same_artist(['Aimer'], 'あいみょん', []))
        self.assertFalse(same_artist(['AI'], 'あいみょん', []))
        self.assertFalse(same_artist(['X'], 'HUNTR/X', []))
        self.assertFalse(same_artist(['Rats'], 'RATS&STAR', []))
        self.assertFalse(same_artist(['New Singer', 'Guest'], 'Original Singer(Feat.Guest)', []))
        self.assertFalse(same_artist(['Guest'], 'Original Singer(Feat.Guest)', []))

    def test_aliases_can_extend_romanization(self):
        self.assertTrue(same_artist(['Stage Name'], 'まふまふ', [['Stage Name', 'Mafumafu']]))
        self.assertIn('mafumafu', artist_forms('Stage Name', [['Stage Name', 'まふまふ']]))


if __name__ == '__main__':
    unittest.main()
