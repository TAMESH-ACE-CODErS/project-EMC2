"""Unit tests for deterministic EMC2 pipeline components."""

from __future__ import annotations

from pathlib import Path

from backend.intelligence.boundaries import detect_moments, snap_boundaries, snap_end_forward
from backend.intelligence.genre import score_genres
from backend.intelligence.quality import boundary_quality, context_completeness
from backend.ingest.downloader import _YdlLogCollector, _claim_url, _is_downloading, _release_url, classify_ytdlp_error, normalize_media_url
from backend.jobs import clip_filename
from backend.media import ffmpeg_cmds as c
from backend.media.outro import resolve_outro_text
from backend.media.watermark import hex_to_rgb, watermark_xy


def test_filename_contract():
    name = clip_filename("funny", 72.3, "a1b2c3d4")
    assert name == "funny(72.3)(a1b2c3d4).mp4"


def test_classify_ffmpeg_merge_error():
    err = classify_ytdlp_error(RuntimeError(
        "ERROR: You have requested merging of multiple formats but ffmpeg is not installed. "
        "Aborting due to --abort-on-error"))
    assert err.code == "ffmpeg_missing"
    assert "ffmpeg" in err.message.lower()


def test_classify_ffmpeg_not_found_error():
    err = classify_ytdlp_error(RuntimeError("ffmpeg not found: no ffmpeg executable"))
    assert err.code == "ffmpeg_missing"


def test_trim_blur_bg_command():
    cmd = c.trim_render_cmd("ffmpeg", "in.mp4", 3.5, 12.0, "out.mp4",
                            aspect="9:16", crop_mode="blurred_bg")
    assert cmd[:6] == ["ffmpeg", "-y", "-ss", "3.500", "-i", "in.mp4"]
    assert "boxblur=20:2" in cmd[cmd.index("-filter_complex") + 1]
    assert "-map" in cmd
    assert "loudnorm=I=-14:TP=-1.5:LRA=11" in cmd


def test_watermark_interval_command():
    cmd = c.trim_render_cmd(
        "ffmpeg", "in.mp4", 0.0, 10.0, "out.mp4",
        watermark_rel="watermark.png",
        watermark_opts={"animation": "fade", "every_sec": 20, "show_sec": 4,
                        "opacity_pct": 80, "position": "top_right", "margin_px": 54},
    )
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "fade=t=in:st=0:d=0.3:alpha=1" in fc
    assert "fade=t=out" in fc
    assert "overlay=x=" in fc
    assert "-loop" in cmd and "-f" in cmd and "lavfi" in cmd


def test_static_watermark_modulo():
    cmd = c.trim_render_cmd(
        "ffmpeg", "in.mp4", 0.0, 10.0, "out.mp4",
        watermark_rel="watermark.png",
        watermark_opts={"animation": "static", "every_sec": 20, "show_sec": 4,
                        "colorchannelmixer": True, "position": "top_right"},
    )
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "between(mod(t,20.000),0,4.000)" in fc
    assert "colorchannelmixer=aa=" in fc


def test_slide_and_concat_commands():
    s = c.slide_segment_cmd("ffmpeg", "slide.png", 2.0, "seg.mp4")
    assert "-loop" in s and "zoompan" in " ".join(s)
    k = c.concat_demuxer_cmd("ffmpeg", "list.txt", "out.mp4")
    assert "-c" in k and "copy" in k
    f = c.concat_filter_cmd("ffmpeg", ["a.mp4", "b.mp4"], "out.mp4")
    assert "concat=n=2:v=1:a=1[v][a]" in f[f.index("-filter_complex") + 1]


def test_audio_commands():
    assert "silencedetect=noise=-35dB:d=0.4" in c.silencedetect_cmd("ffmpeg", "a.mp4")
    assert "print_format=json" in " ".join(c.loudnorm_measure_cmd("ffmpeg", "a.mp4"))
    apply_cmd = c.loudnorm_apply_cmd("ffmpeg", "a.mp4", "b.mp4", {
        "input_i": "-20", "input_tp": "-2", "input_lra": "7",
        "input_thresh": "-30", "target_offset": "0.2",
    })
    assert "measured_I=-20" in " ".join(apply_cmd)


def test_watermark_positions_and_color():
    assert hex_to_rgb("#C9A227") == (201, 162, 39)
    assert watermark_xy(1080, 1920, 200, 60, "top_right", 54) == (826, 54)
    assert watermark_xy(1920, 1080, 200, 60, "bottom_left", 48) == (48, 972)


def test_smart_boundaries_and_moments():
    words = [
        {"text": "Hello", "start": 1.0, "end": 1.4},
        {"text": "there", "start": 1.5, "end": 2.0},
        {"text": "haha", "start": 2.0, "end": 2.5},
        {"text": "that", "start": 4.0, "end": 4.4},
        {"text": "was", "start": 4.4, "end": 4.8},
        {"text": "funny!", "start": 4.8, "end": 5.4},
    ]
    st, en, meta = snap_boundaries(words, 2.2, 5.0, 1.0, 1.0, 2.0, duration=10.0)
    assert st >= 0 and en <= 10.0 and en > st
    moments = detect_moments(words, duration=10.0)
    assert len(moments) >= 1
    assert moments[0]["end_sec"] > moments[0]["start_sec"]


def test_genre_and_quality_scoring():
    ranked = score_genres("haha that was hilarious lol everyone laughed")
    assert ranked[0]["genre"] in ("funny", "comedy")
    assert 0 < ranked[0]["confidence"] <= 98
    words = [{"text": "Hello", "start": 0.0, "end": 0.5},
             {"text": "world.", "start": 0.6, "end": 1.1}]
    bq = boundary_quality(words, 0.0, 1.1)
    cq = context_completeness(words, 0.0, 1.1)
    assert 0 <= bq["score"] <= 100 and 0 <= cq["score"] <= 100


def test_normalize_youtube_share_url():
    url = "https://youtu.be/53hNjHwu_yQ?si=Fn1JlwCXqlekFt5P"
    assert normalize_media_url(url) == "https://www.youtube.com/watch?v=53hNjHwu_yQ"


def test_ydl_log_collector_prefers_warnings_and_errors():
    col = _YdlLogCollector()
    for i in range(30):
        col.debug(f"progress line {i}")
    col.warning("No supported JavaScript runtime could be found")
    col.error("unable to extract video data")
    text = col.text()
    assert "JavaScript runtime" in text
    assert "unable to extract video data" in text
    assert "progress line 29" not in text  # debug noise never beats real errors
    # debug-only capture still surfaces something
    col2 = _YdlLogCollector()
    col2.debug("only a debug line")
    assert "only a debug line" in col2.text()


def test_normalize_youtube_shorts_url():
    url = "https://www.youtube.com/shorts/abc123XYZ?feature=share"
    assert normalize_media_url(url) == "https://www.youtube.com/watch?v=abc123XYZ"


def test_detect_moments_multi_window_long_video():
    # 5 minutes of transcript with sentence boundaries every ~10s.
    words = []
    t = 0.0
    for i in range(60):
        words.append({"text": f"sentence{i}", "start": t, "end": t + 4.5})
        words.append({"text": "end.", "start": t + 4.6, "end": t + 4.9})
        t += 5.0
    moments = detect_moments(words, target_duration=30.0, max_candidates=8, duration=300.0,
                             min_duration=20.0, max_duration=60.0)
    assert len(moments) >= 3
    ordered = sorted(moments, key=lambda m: m["start_sec"])
    for a, b in zip(ordered, ordered[1:]):
        # overlap is allowed but only as a meaningful bridge (never a near-duplicate)
        inter = max(0.0, min(a["end_sec"], b["end_sec"]) - max(a["start_sec"], b["start_sec"]))
        ratio = inter / max(1e-6, min(a["end_sec"] - a["start_sec"], b["end_sec"] - b["start_sec"]))
        assert ratio <= 0.36
        assert 20.0 <= (a["end_sec"] - a["start_sec"]) <= 65.0
    # explicit non-overlapping mode still works
    no_ov = detect_moments(words, target_duration=30.0, max_candidates=8, duration=300.0,
                           min_duration=20.0, max_duration=60.0, allow_overlap=False)
    ordered2 = sorted(no_ov, key=lambda m: m["start_sec"])
    for a, b in zip(ordered2, ordered2[1:]):
        assert a["end_sec"] <= b["start_sec"] + 0.01


def test_snap_end_forward_never_cuts_punchline():
    words = [
        {"text": "so", "start": 0.0, "end": 0.4},
        {"text": "then", "start": 0.4, "end": 0.8},
        {"text": "he", "start": 0.8, "end": 1.2},
        {"text": "said", "start": 1.2, "end": 1.6},
        {"text": "wait", "start": 1.6, "end": 2.0},
        {"text": "for", "start": 2.0, "end": 2.4},
        {"text": "it.", "start": 2.4, "end": 2.8},
    ]
    # mid-clause cut extends forward to the sentence end + tail pad
    assert snap_end_forward(words, 2.2) == 4.0
    # already at a sentence end: just add the tail pad
    assert snap_end_forward(words, 2.8) == 4.0
    # hard limit (media duration) wins over the grace allowance
    assert snap_end_forward(words, 2.2, hard_limit=2.5) == 2.5
    # a cut inside a word never lands inside a word
    r = snap_end_forward(words, 1.15)
    assert not any(float(w["start"]) < r < float(w["end"]) for w in words)


def test_snap_end_forward_incomplete_clause_extends():
    words = [
        {"text": "it", "start": 0.0, "end": 0.3},
        {"text": "was", "start": 0.3, "end": 0.6},
        {"text": "funny,", "start": 0.6, "end": 1.0},
        {"text": "but", "start": 1.0, "end": 1.3},
        {"text": "wait.", "start": 1.3, "end": 1.8},
    ]
    # ending on a dangling ", but" clause extends to the next sentence end
    assert snap_end_forward(words, 1.0) == 3.0


def test_detect_moments_ends_on_punchline():
    # 80s of dense words (no punctuation) with one "punchline!" at 64s.
    words = [{"text": f"w{i}", "start": i * 0.8, "end": i * 0.8 + 0.8} for i in range(80)]
    words.append({"text": "punchline!", "start": 64.0, "end": 65.2})
    moments = detect_moments(words, target_duration=30.0, max_candidates=3,
                            duration=80.0, min_duration=20.0, max_duration=60.0)
    cover = [m for m in moments if m["start_sec"] <= 64.0 <= m["end_sec"]]
    assert cover, "no candidate window covers the punchline"
    assert cover[0]["end_sec"] >= 65.2  # never cut before the payoff


def test_resolve_outro_text():
    assert resolve_outro_text("none") == ""
    assert resolve_outro_text(None) == ""
    assert resolve_outro_text("follow") == "Follow for more stories like this."
    assert "part two" in resolve_outro_text("part2")
    assert resolve_outro_text("custom", "  Subscribe now!  ") == "Subscribe now!"
    assert resolve_outro_text("custom", None) == ""
    assert len(resolve_outro_text("custom", "x" * 300)) == 200


def test_outro_endcard_cmd():
    cmd = c.outro_endcard_cmd("ffmpeg", "outro.mp3", 3.2, "card.mp4", aspect="9:16")
    assert "color=c=0x0B0D10:s=1080x1920:r=30" in cmd
    assert cmd[cmd.index("-t") + 1] == "3.200"
    assert "-shortest" in cmd
    # stereo audio matches the main clip for concat
    assert cmd[cmd.index("-ac") + 1] == "2"


def test_concat_filter_cmd_normalizes_audio():
    f = c.concat_filter_cmd("ffmpeg", ["a.mp4", "b.mp4"], "out.mp4")
    assert f[f.index("-ar") + 1] == "44100"
    assert f[f.index("-ac") + 1] == "2"
    fc = f[f.index("-filter_complex") + 1]
    assert "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo" in fc
    assert "concat=n=2:v=1:a=1[v][a]" in fc


def test_detect_moments_allows_bridge_overlap_not_near_duplicate():
    # Two clear stories separated by a pause; overlap allowed but bounded.
    words = []
    t = 0.0
    for i in range(20):
        words.append({"text": f"a{i}", "start": t, "end": t + 1.2})
        words.append({"text": "end.", "start": t + 1.3, "end": t + 1.8})
        t += 2.0
    moments = detect_moments(words, target_duration=20.0, max_candidates=6, duration=60.0,
                             min_duration=10.0, max_duration=30.0, allow_overlap=True,
                             max_overlap_ratio=0.35)
    assert len(moments) >= 2
    ordered = sorted(moments, key=lambda m: m["start_sec"])
    for a, b in zip(ordered, ordered[1:]):
        inter = max(0.0, min(a["end_sec"], b["end_sec"]) - max(a["start_sec"], b["start_sec"]))
        ratio = inter / max(1e-6, min(a["end_sec"] - a["start_sec"], b["end_sec"] - b["start_sec"]))
        assert ratio <= 0.36  # bridge ok, near-duplicate not ok


def test_detect_moments_prefers_topic_transition_break():
    # A long pause + transition phrase marks a new story; first window should not blend past it.
    words = [
        {"text": "story", "start": 0.0, "end": 0.5},
        {"text": "one.", "start": 0.5, "end": 1.0},
        {"text": "keeps", "start": 1.0, "end": 1.5},
        {"text": "going.", "start": 1.5, "end": 2.0},
        # gap >= 1.5s, then a transition phrase
        {"text": "anyway", "start": 4.0, "end": 4.4},
        {"text": "story", "start": 4.4, "end": 4.8},
        {"text": "two.", "start": 4.8, "end": 5.2},
        {"text": "ends.", "start": 8.0, "end": 8.5},
    ]
    moments = detect_moments(words, target_duration=20.0, max_candidates=4, duration=10.0,
                             min_duration=2.0, max_duration=20.0, allow_overlap=False)
    assert moments
    # no candidate should start before story-two begins and end after it starts in a way that blends;
    # at minimum, we get a split around the transition (a cut at or before ~4.0 is preferred)
    starts = [m["start_sec"] for m in moments]
    ends = [m["end_sec"] for m in moments]
    assert any(e <= 4.2 for e in ends) or any(s >= 3.8 for s in starts)


def test_url_inflight_lock():
    url = "https://www.youtube.com/watch?v=abc123"
    assert not _is_downloading(url)
    assert _claim_url(url)
    assert _is_downloading(url)
    assert not _claim_url(url)  # second claim rejected
    _release_url(url)
    assert not _is_downloading(url)
    assert _claim_url(url)
    _release_url(url)
