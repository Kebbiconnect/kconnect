"""§57 (owner, 13 Dec 2026): embedded video — YouTube/TikTok/
Facebook only, Instagram excluded, click-to-play facade with no
third-party load until tapped. Parser, model, facade rendering
and API serializer coverage."""
from django.core.exceptions import ValidationError
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase

from campaigns.models import Campaign
from core.models import CommunityInitiative, CommunityVoicePost, Opportunity
from core.video import VideoError, clean_video_url, parse_video_url

YT = 'dQw4w9WgXcQ'
TT = '7312345678901234567'
FB = '1234567890123456'


class ParseYouTubeTests(SimpleTestCase):
    def test_watch_spellings(self):
        for url in (
                f'https://www.youtube.com/watch?v={YT}',
                f'https://youtube.com/watch?v={YT}&t=42s&si=abc',
                f'http://m.youtube.com/watch?v={YT}',
                f'www.youtube.com/watch?v={YT}',
                f'youtube.com/watch?v={YT}',
                f'https://music.youtube.com/watch?v={YT}',
                f'https://youtu.be/{YT}?si=xyz',
                f'youtu.be/{YT}',
                f'https://www.youtube.com/live/{YT}',
                f'https://www.youtube.com/embed/{YT}',
                f'https://www.youtube-nocookie.com/embed/{YT}?rel=0',
        ):
            ref = parse_video_url(url)
            self.assertEqual(ref.provider, 'youtube', url)
            self.assertEqual(ref.video_id, YT, url)
            self.assertEqual(ref.orientation, 'landscape', url)
            self.assertEqual(
                ref.canonical_url,
                f'https://www.youtube.com/watch?v={YT}', url)
            self.assertEqual(
                ref.embed_url,
                f'https://www.youtube-nocookie.com/embed/{YT}?rel=0', url)
            self.assertNotIn('autoplay', ref.embed_url)

    def test_shorts_are_portrait_and_stay_shorts(self):
        ref = parse_video_url(f'https://www.youtube.com/shorts/{YT}?feature=share')
        self.assertEqual(ref.orientation, 'portrait')
        self.assertEqual(ref.canonical_url,
                         f'https://www.youtube.com/shorts/{YT}')
        # Re-parsing the stored canonical link keeps the shape.
        self.assertEqual(parse_video_url(ref.canonical_url).orientation,
                         'portrait')

    def test_thumbnail_derived(self):
        ref = parse_video_url(f'https://youtu.be/{YT}')
        self.assertEqual(ref.thumbnail_url,
                         f'https://i.ytimg.com/vi/{YT}/hqdefault.jpg')


class ParseTikTokTests(SimpleTestCase):
    def test_video_spellings(self):
        for url in (
                f'https://www.tiktok.com/@kebbi.voice/video/{TT}',
                f'https://www.tiktok.com/@kebbi.voice/video/{TT}?is_from_webapp=1',
                f'tiktok.com/@kebbi_voice/video/{TT}',
                f'https://m.tiktok.com/@kebbi.voice/video/{TT}',
                f'https://www.tiktok.com/embed/v2/{TT}',
                f'https://www.tiktok.com/player/v1/{TT}',
        ):
            ref = parse_video_url(url)
            self.assertEqual(ref.provider, 'tiktok', url)
            self.assertEqual(ref.video_id, TT, url)
            self.assertEqual(ref.orientation, 'portrait', url)
            self.assertEqual(ref.embed_url,
                             f'https://www.tiktok.com/embed/v2/{TT}', url)
            self.assertNotIn('autoplay', ref.embed_url)

    def test_username_kept_in_canonical(self):
        ref = parse_video_url(f'https://www.tiktok.com/@kebbi.voice/video/{TT}')
        self.assertEqual(ref.canonical_url,
                         f'https://www.tiktok.com/@kebbi.voice/video/{TT}')

    def test_short_links_rejected_with_guidance(self):
        for url in ('https://vm.tiktok.com/ZMhAbCdEf/',
                    'https://vt.tiktok.com/ZSAbCdEf/',
                    'https://www.tiktok.com/t/ZTAbCdEf/'):
            with self.assertRaises(VideoError) as caught:
                parse_video_url(url)
            self.assertEqual(caught.exception.code, 'invalid_video_url')
            self.assertIn('full link', caught.exception.message)


class ParseFacebookTests(SimpleTestCase):
    def test_watch_and_videos_spellings(self):
        for url in (
                f'https://www.facebook.com/watch/?v={FB}',
                f'https://www.facebook.com/watch?v={FB}',
                f'https://m.facebook.com/watch/?v={FB}',
                f'facebook.com/watch/?v={FB}',
                f'https://www.facebook.com/kebbi.page/videos/{FB}/',
                f'https://www.facebook.com/kebbi.page/videos/some-title/{FB}/',
                f'https://www.facebook.com/video.php?v={FB}',
        ):
            ref = parse_video_url(url)
            self.assertEqual(ref.provider, 'facebook', url)
            self.assertEqual(ref.video_id, FB, url)
            self.assertEqual(ref.orientation, 'landscape', url)
            self.assertTrue(ref.embed_url.startswith(
                'https://www.facebook.com/plugins/video.php?href='), url)
            self.assertNotIn('autoplay', ref.embed_url)

    def test_reel_is_portrait(self):
        ref = parse_video_url(f'https://www.facebook.com/reel/{FB}')
        self.assertEqual(ref.orientation, 'portrait')
        self.assertEqual(ref.canonical_url,
                         f'https://www.facebook.com/reel/{FB}')

    def test_share_and_fb_watch(self):
        # §64 (13 Dec 2026): share links cannot embed — the player
        # shows "Video unavailable" for a public video. They are
        # refused at save time; a legacy stored share link parses
        # only for rendering, with no embed URL (link card).
        for url in ('https://www.facebook.com/share/v/AbC123xYz/',
                    'https://www.facebook.com/share/r/AbC123xYz/',
                    'https://fb.watch/AbC123xYz/'):
            with self.assertRaises(VideoError) as caught:
                parse_video_url(url)
            self.assertEqual(caught.exception.code, 'facebook_share_link')
            self.assertIn('/reel/', caught.exception.message)
        ref = parse_video_url('https://www.facebook.com/share/r/AbC123xYz/',
                              legacy_share=True)
        self.assertEqual(ref.orientation, 'portrait')
        self.assertEqual(ref.embed_url, '')
        ref = parse_video_url('https://fb.watch/AbC123xYz/',
                              legacy_share=True)
        self.assertEqual(ref.canonical_url, 'https://fb.watch/AbC123xYz')
        self.assertEqual(ref.embed_url, '')

    def test_plugin_embed_url_round_trips(self):
        ref = parse_video_url(f'https://www.facebook.com/watch/?v={FB}')
        again = parse_video_url(ref.embed_url)
        self.assertEqual(again.video_id, FB)


class RejectionTests(SimpleTestCase):
    def assert_code(self, url, code):
        with self.assertRaises(VideoError) as caught:
            parse_video_url(url)
        self.assertEqual(caught.exception.code, code, url)
        return caught.exception

    def test_instagram_excluded_with_clear_message(self):
        for url in ('https://www.instagram.com/reel/AbC123xYz/',
                    'https://instagram.com/p/AbC123xYz/',
                    'https://instagr.am/reel/AbC123xYz/'):
            exc = self.assert_code(url, 'instagram_video_not_supported')
            self.assertIn('Instagram videos cannot be added here',
                          exc.message)

    def test_unknown_domains_rejected(self):
        for url in ('https://vimeo.com/123456789',
                    'https://x.com/user/status/123',
                    'https://example.com/video/1',
                    # Lookalike hosts must not pass as the real thing.
                    f'https://youtube.com.evil.example/watch?v={YT}',
                    f'https://notyoutube.com/watch?v={YT}'):
            self.assert_code(url, 'unsupported_video_provider')

    def test_malformed_known_hosts_rejected(self):
        for url in ('https://www.youtube.com/watch?v=short',
                    'https://www.youtube.com/watch',
                    'https://www.youtube.com/@channel',
                    'https://youtu.be/',
                    'https://www.tiktok.com/@kebbi.voice',
                    'https://www.tiktok.com/@kebbi.voice/video/abc',
                    'https://www.facebook.com/some.page',
                    'https://www.facebook.com/watch/?v=abc',
                    'https://www.facebook.com/reel/'):
            self.assert_code(url, 'invalid_video_url')

    def test_injection_attempts_rejected(self):
        for url in (f'<iframe src="https://www.youtube.com/embed/{YT}"></iframe>',
                    f'https://www.youtube.com/watch?v={YT}"><script>alert(1)</script>',
                    'javascript:alert(1)',
                    'data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==',
                    f'https://www.youtube.com:8443/watch?v={YT}',
                    f'https://user:pass@www.youtube.com/watch?v={YT}',
                    f'https://www.youtube.com@evil.example/watch?v={YT}',
                    'not a url at all'):
            with self.assertRaises(VideoError, msg=url):
                parse_video_url(url)

    def test_blank_is_no_video(self):
        self.assertIsNone(parse_video_url(''))
        self.assertIsNone(parse_video_url('   '))
        self.assertIsNone(parse_video_url(None))
        self.assertEqual(clean_video_url(''), '')

    def test_clean_video_url_canonicalises_and_messages(self):
        self.assertEqual(clean_video_url(f'youtu.be/{YT}?si=x'),
                         f'https://www.youtube.com/watch?v={YT}')
        with self.assertRaises(ValidationError) as caught:
            clean_video_url('https://www.instagram.com/reel/AbC123xYz/')
        self.assertIn('Instagram', caught.exception.messages[0])


class ModelVideoTests(TestCase):
    def test_campaign_derived_properties(self):
        article = Campaign(title='T', slug='t',
                           video_url=f'https://youtu.be/{YT}')
        self.assertEqual(article.video_provider, 'youtube')
        self.assertEqual(article.video_id, YT)
        self.assertIn('youtube-nocookie', article.video_embed_url)
        self.assertEqual(article.video_orientation, 'landscape')

    def test_clean_canonicalises_and_rejects_instagram(self):
        opp = Opportunity(title='T', slug='t', provider='P',
                          description='D',
                          video_url=f'www.tiktok.com/@a.b/video/{TT}')
        opp.clean()
        self.assertEqual(opp.video_url,
                         f'https://www.tiktok.com/@a.b/video/{TT}')
        bad = CommunityVoicePost(
            title='T', body='B', attribution='A', category='COMMUNITY',
            source_url='https://example.com/post',
            video_url='https://www.instagram.com/reel/AbC123xYz/')
        with self.assertRaises(ValidationError) as caught:
            bad.clean()
        self.assertIn('video_url', caught.exception.message_dict)

    def test_invalid_stored_value_renders_nothing_not_crash(self):
        initiative = CommunityInitiative(
            title='T', category='PROJECT', description='D',
            location_text='Birnin Kebbi',
            video_url='https://example.com/not-a-video')
        self.assertIsNone(initiative.video)
        self.assertEqual(initiative.video_provider, '')


def render_card(obj):
    template = Template('{% load kpn_video %}{% video_card obj %}')
    return template.render(Context({'obj': obj}))


class FacadeRenderTests(SimpleTestCase):
    def test_facade_has_no_third_party_load(self):
        article = Campaign(title='Flood video', slug='flood',
                           video_url=f'https://www.youtube.com/watch?v={YT}')
        html = render_card(article)
        self.assertIn('kpn-video-card', html)
        self.assertIn('data-provider="youtube"', html)
        self.assertIn(f'data-video-id="{YT}"', html)
        self.assertIn('Tap to load the YouTube player', html)
        # The whole point of the facade: nothing third-party in the
        # initial HTML — no iframe, no external script/image, no
        # embed host, no autoplay.
        self.assertNotIn('<iframe', html)
        self.assertNotIn('youtube-nocookie', html)
        self.assertNotIn('i.ytimg.com', html)
        self.assertNotIn('autoplay', html)
        self.assertNotIn('<script', html)
        # Graceful fallback link is always present.
        self.assertIn(f'href="https://www.youtube.com/watch?v={YT}"', html)

    def test_portrait_card_class(self):
        post = CommunityVoicePost(
            title='Voice', body='B', attribution='A',
            category='COMMUNITY', source_url='https://example.com/p',
            video_url=f'https://www.tiktok.com/@a.b/video/{TT}')
        html = render_card(post)
        self.assertIn('kpn-video-portrait', html)
        self.assertIn('data-provider="tiktok"', html)
        self.assertNotIn('<iframe', html)
        self.assertNotIn('tiktok.com/embed', html)

    def test_no_explanatory_line_under_card(self):
        # §64 owner: delete "Nothing loads from X until you tap play."
        article = Campaign(
            title='Dambe', slug='dambe',
            video_url='https://www.facebook.com/reel/2031517491140106/')
        html = render_card(article)
        self.assertNotIn('Nothing loads', html)
        self.assertIn('Open on Facebook', html)

    def test_legacy_share_link_renders_link_card(self):
        # §64: stored share link (the live Dambe story) must not
        # produce a broken player; the card links to Facebook.
        article = Campaign(
            title='Dambe', slug='dambe',
            video_url='https://www.facebook.com/share/v/1JEwjvKfea/')
        html = render_card(article)
        self.assertIn('kpn-video-card', html)
        self.assertIn('https://www.facebook.com/share/v/1JEwjvKfea/', html)
        self.assertEqual(article.video_embed_url, '')

    def test_no_video_renders_nothing(self):
        article = Campaign(title='Plain', slug='plain')
        self.assertEqual(render_card(article).strip(), '')

    def test_title_is_escaped(self):
        article = Campaign(title='<script>alert(1)</script>', slug='x',
                           video_url=f'https://youtu.be/{YT}')
        html = render_card(article)
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;', html)


class SerializerVideoTests(TestCase):
    def test_campaign_serializer_exposes_video_fields(self):
        from rest_api.serializers import CampaignSerializer
        article = Campaign(title='T', slug='t',
                           video_url=f'https://youtu.be/{YT}')
        data = CampaignSerializer(article).data
        self.assertEqual(data['video_provider'], 'youtube')
        self.assertEqual(data['video_id'], YT)
        self.assertIn('youtube-nocookie', data['video_embed_url'])
        self.assertEqual(data['video_orientation'], 'landscape')
        self.assertTrue(data['video_thumbnail_url'])

    def test_article_write_serializer_validates_video(self):
        from rest_api.serializers import ArticleWriteSerializer
        ok = ArticleWriteSerializer(data={
            'title': 'T', 'category': 'GENERAL',
            'video_url': f'youtu.be/{YT}?si=x'})
        self.assertTrue(ok.is_valid(), ok.errors)
        self.assertEqual(ok.validated_data['video_url'],
                         f'https://www.youtube.com/watch?v={YT}')
        bad = ArticleWriteSerializer(data={
            'title': 'T', 'category': 'GENERAL',
            'video_url': 'https://www.instagram.com/reel/AbC123xYz/'})
        self.assertFalse(bad.is_valid())
        self.assertIn('Instagram', str(bad.errors['video_url'][0]))
