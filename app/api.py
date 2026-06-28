import re
import io
import tempfile
import os
from datetime import date, timedelta
from flask import Blueprint, request, jsonify, current_app
from flask_login import login_required, current_user
from app import db
from app.models import (
    Word, Sentence, StandaloneSentence, Cluster, ClusterItem,
    PalacePosition, DictEntry,
)

api_bp = Blueprint("api", __name__)


def _next_review_date(review_count: int) -> str:
    intervals = current_app.config["REVIEW_INTERVALS"]
    idx = min(review_count, len(intervals) - 1)
    delta = intervals[idx]
    return (date.today() + timedelta(days=delta)).isoformat()


# ── Dictionary (shared, no auth required) ─────────────────────────────────────

def _lookup(word: str) -> tuple[str, str, str]:
    """Look up word or phrase. Tries: ECDICT → Free Dictionary API → split words."""
    word = word.strip().lower()

    entry = DictEntry.query.filter(
        db.func.lower(DictEntry.word) == word
    ).first()
    if entry:
        return entry.phonetic or "", entry.definition_en or "", entry.definition_zh or ""

    if " " in word:
        from app.freedict import fetch_definition
        phonetic, def_en = fetch_definition(word)
        if def_en:
            return phonetic, def_en, ""

        # Fallback: batch lookup each word individually
        parts = word.split()
        entries = DictEntry.query.filter(
            db.func.lower(DictEntry.word).in_(parts)
        ).all()
        if entries:
            entry_map = {e.word.lower(): e for e in entries}
            phonetics = [entry_map[p].phonetic for p in parts if p in entry_map and entry_map[p].phonetic]
            combined_zh = [f"{p}: {entry_map[p].definition_zh.split(chr(10))[0]}" for p in parts if p in entry_map and entry_map[p].definition_zh]
            combined_en = [f"{p}: {entry_map[p].definition_en.split(chr(10))[0]}" for p in parts if p in entry_map and entry_map[p].definition_en]
            if combined_zh or combined_en:
                return " ".join(phonetics), "\n".join(combined_en), "\n".join(combined_zh)

    return "", "", ""


@api_bp.route("/api/dictionary", methods=["POST"])
@login_required
def api_dictionary():
    data = request.get_json() or {}
    words = data.get("words", [])
    results = []
    for w in words:
        w = (w or "").strip().lower()
        if not w or not re.match(r"^[a-zA-Z]", w):
            continue
        phonetic, def_en, def_zh = _lookup(w)
        exists = Word.query.filter_by(user_id=current_user.id, word=w).first() is not None
        results.append({
            "word": w,
            "phonetic": phonetic,
            "def_zh": def_zh,
            "def_en": def_en,
            "added": exists,
        })
    return jsonify(results)


@api_bp.route("/api/extras/<word>")
@login_required
def api_extras(word):
    """Fetch examples + synonyms from Free Dictionary API."""
    try:
        from app.freedict import fetch_extras
        examples, synonyms = fetch_extras(word)
    except Exception:
        examples, synonyms = [], []
    return jsonify({"examples": examples, "synonyms": synonyms})


# ── Words ─────────────────────────────────────────────────────────────���───────

@api_bp.route("/api/words")
@login_required
def api_words():
    words = Word.query.filter_by(user_id=current_user.id).order_by(Word.created_at.desc()).all()
    result = []
    for w in words:
        sents = [s.sentence for s in w.example_sentences.order_by(Sentence.added_at).all()]
        result.append({
            "id": w.id,
            "word": w.word,
            "definition_zh": w.definition_zh,
            "definition_en": w.definition_en,
            "phonetic": w.phonetic,
            "created_at": w.created_at,
            "review_count": w.review_count,
            "next_review": w.next_review,
            "sentences": sents,
        })
    return jsonify(result)


@api_bp.route("/api/words/<int:word_id>", methods=["DELETE"])
@login_required
def api_delete_word(word_id):
    word = Word.query.filter_by(id=word_id, user_id=current_user.id).first_or_404()
    # Remove from clusters
    ClusterItem.query.filter_by(item_type="word", item_id=word_id).delete()
    db.session.delete(word)
    db.session.commit()
    return jsonify({"ok": True})


# ── Due / Review ─────���────────────────────────────────────────────────────────

@api_bp.route("/api/due")
@login_required
def api_due():
    today = date.today().isoformat()
    words = Word.query.filter(
        Word.user_id == current_user.id,
        Word.next_review <= today,
    ).order_by(Word.review_count.asc(), Word.created_at.desc()).limit(100).all()
    return jsonify([{
        "id": w.id,
        "word": w.word,
        "definition_zh": w.definition_zh,
        "definition_en": w.definition_en,
        "phonetic": w.phonetic,
        "review_count": w.review_count,
        "created_at": w.created_at,
        "next_review": w.next_review,
    } for w in words])


@api_bp.route("/api/review/<int:word_id>", methods=["POST"])
@login_required
def api_review(word_id):
    word = Word.query.filter_by(id=word_id, user_id=current_user.id).first_or_404()
    today = date.today().isoformat()
    word.review_count += 1
    word.last_reviewed = today
    word.next_review = _next_review_date(word.review_count)
    db.session.commit()
    return jsonify({"ok": True})


# ── Sentences ─────────────────���───────────────────────────────────────────────

@api_bp.route("/api/sentences")
@login_required
def api_sentences():
    rows = StandaloneSentence.query.filter_by(user_id=current_user.id)\
        .order_by(StandaloneSentence.created_at.desc()).all()
    return jsonify([{
        "id": s.id,
        "text": s.text,
        "translation": s.translation,
        "structure": s.structure,
        "context": s.context,
        "created_at": s.created_at,
    } for s in rows])


@api_bp.route("/api/sentences", methods=["POST"])
@login_required
def api_sentence_create():
    data = request.get_json() or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"ok": False}), 400
    existing = StandaloneSentence.query.filter_by(
        user_id=current_user.id, text=text
    ).first()
    if existing:
        return jsonify({"ok": True, "id": existing.id, "new": False})
    sent = StandaloneSentence(
        user_id=current_user.id,
        text=text,
        translation=data.get("translation", ""),
        structure=data.get("structure", ""),
        context=data.get("context", ""),
        created_at=date.today().isoformat(),
    )
    db.session.add(sent)
    db.session.commit()
    return jsonify({"ok": True, "id": sent.id, "new": True})


@api_bp.route("/api/sentences/<int:sid>", methods=["DELETE"])
@login_required
def api_sentence_delete(sid):
    sent = StandaloneSentence.query.filter_by(id=sid, user_id=current_user.id).first_or_404()
    ClusterItem.query.filter_by(item_type="sentence", item_id=sid).delete()
    db.session.delete(sent)
    db.session.commit()
    return jsonify({"ok": True})


# ── Clusters ────────��──────────────────────────��──────────────────────────────

_DEFAULT_COLORS = [
    "#FFD6E0", "#FFE9C9", "#FFF6C9", "#D6F4D6",
    "#C9F0F0", "#D6E4FF", "#E5D6FF", "#FFD6F0",
]


@api_bp.route("/api/clusters")
@login_required
def api_clusters():
    clusters = Cluster.query.filter_by(user_id=current_user.id)\
        .order_by(Cluster.position, Cluster.id).all()
    result = []
    for cl in clusters:
        items = []
        for ci in cl.items.order_by(ClusterItem.position, ClusterItem.id).all():
            if ci.item_type == "word":
                w = Word.query.get(ci.item_id)
                if w and w.user_id == current_user.id:
                    items.append({
                        "type": "word", "id": w.id, "word": w.word,
                        "definition_zh": w.definition_zh, "phonetic": w.phonetic,
                    })
            else:
                s = StandaloneSentence.query.get(ci.item_id)
                if s and s.user_id == current_user.id:
                    items.append({
                        "type": "sentence", "id": s.id, "text": s.text,
                        "translation": s.translation, "structure": s.structure,
                    })
        result.append({
            "id": cl.id, "name": cl.name, "emoji": cl.emoji,
            "color": cl.color, "position": cl.position, "items": items,
        })
    return jsonify(result)


@api_bp.route("/api/clusters", methods=["POST"])
@login_required
def api_cluster_create():
    data = request.get_json() or {}
    max_pos = db.session.query(db.func.coalesce(db.func.max(Cluster.position), -1))\
        .filter_by(user_id=current_user.id).scalar()
    color = data.get("color") or _DEFAULT_COLORS[(max_pos + 1) % len(_DEFAULT_COLORS)]
    cl = Cluster(
        user_id=current_user.id,
        name=(data.get("name") or "").strip() or "New Group",
        emoji=data.get("emoji") or "",
        color=color,
        position=max_pos + 1,
        created_at=date.today().isoformat(),
    )
    db.session.add(cl)
    db.session.commit()
    return jsonify({"id": cl.id})


@api_bp.route("/api/clusters/<int:cid>", methods=["PATCH"])
@login_required
def api_cluster_update(cid):
    cl = Cluster.query.filter_by(id=cid, user_id=current_user.id).first_or_404()
    data = request.get_json() or {}
    if "name" in data:
        cl.name = (data["name"] or "").strip() or "New Group"
    if "emoji" in data:
        cl.emoji = data["emoji"] or ""
    if "color" in data:
        cl.color = data["color"]
    db.session.commit()
    return jsonify({"ok": True})


@api_bp.route("/api/clusters/<int:cid>", methods=["DELETE"])
@login_required
def api_cluster_delete(cid):
    cl = Cluster.query.filter_by(id=cid, user_id=current_user.id).first_or_404()
    db.session.delete(cl)
    db.session.commit()
    return jsonify({"ok": True})


@api_bp.route("/api/clusters/<int:cid>/items", methods=["POST"])
@login_required
def api_cluster_add_item(cid):
    Cluster.query.filter_by(id=cid, user_id=current_user.id).first_or_404()
    data = request.get_json() or {}
    item_type = data.get("item_type", "")
    try:
        item_id = int(data.get("item_id", 0))
    except (ValueError, TypeError):
        return jsonify({"ok": False}), 400
    if item_type not in ("word", "sentence"):
        return jsonify({"ok": False}), 400
    # Verify the item belongs to this user
    if item_type == "word":
        if not Word.query.filter_by(id=item_id, user_id=current_user.id).first():
            return jsonify({"ok": False}), 403
    else:
        if not StandaloneSentence.query.filter_by(id=item_id, user_id=current_user.id).first():
            return jsonify({"ok": False}), 403
    existing = ClusterItem.query.filter_by(
        cluster_id=cid, item_type=item_type, item_id=item_id
    ).first()
    if existing:
        return jsonify({"ok": False})
    max_pos = db.session.query(db.func.coalesce(db.func.max(ClusterItem.position), -1))\
        .filter_by(cluster_id=cid).scalar()
    ci = ClusterItem(
        cluster_id=cid, item_type=item_type, item_id=item_id,
        position=max_pos + 1, added_at=date.today().isoformat(),
    )
    db.session.add(ci)
    db.session.commit()
    return jsonify({"ok": True})


@api_bp.route("/api/clusters/<int:cid>/items", methods=["DELETE"])
@login_required
def api_cluster_remove_item(cid):
    Cluster.query.filter_by(id=cid, user_id=current_user.id).first_or_404()
    item_type = request.args.get("item_type", "")
    try:
        item_id = int(request.args.get("item_id", "0"))
    except (ValueError, TypeError):
        return jsonify({"ok": False}), 400
    ClusterItem.query.filter_by(
        cluster_id=cid, item_type=item_type, item_id=item_id
    ).delete()
    db.session.commit()
    return jsonify({"ok": True})


# ── Import ────────────��──────────────────────────��────────────────────────────

def _extract_words_from_text(text: str) -> list[str]:
    tokens = re.split(r"[,\n\r\t;|]+", text)
    words = []
    seen = set()
    for token in tokens:
        for part in token.strip().split():
            w = re.sub(r"[^a-zA-Z'-]", "", part).strip("'-").lower()
            if w and len(w) >= 2 and re.match(r"^[a-zA-Z]", w) and w not in seen:
                seen.add(w)
                words.append(w)
    return words


_MOBILE_STOP_WORDS = frozenset(
    "the a an and or but if in on at to for of with about as by from is are "
    "was were be been being it this that these those i you he she we they my "
    "your his her our their do does did can could should would will may might "
    "not no so than then there here when where what who which how".split()
)


def _save_word_for_user(raw_word: str) -> tuple[bool, str]:
    w = (raw_word or "").strip().lower()
    if not w:
        return False, ""
    if Word.query.filter_by(user_id=current_user.id, word=w).first():
        return False, w
    phonetic, def_en, def_zh = _lookup(w)
    if not def_zh and not def_en:
        def_zh = "(no definition)"
    today = date.today().isoformat()
    word_obj = Word(
        user_id=current_user.id,
        word=w,
        definition_zh=def_zh,
        definition_en=def_en,
        phonetic=phonetic,
        created_at=today,
        next_review=(date.today() + timedelta(days=1)).isoformat(),
    )
    db.session.add(word_obj)
    return True, w


def _save_standalone_for_user(text: str, *, translation: str = "",
                              structure: str = "", context: str = "") -> tuple[bool, int | None]:
    text = (text or "").strip()
    if not text:
        return False, None
    existing = StandaloneSentence.query.filter_by(
        user_id=current_user.id, text=text
    ).first()
    if existing:
        changed = False
        if translation and not existing.translation:
            existing.translation = translation
            changed = True
        if structure and not existing.structure:
            existing.structure = structure
            changed = True
        if context and not existing.context:
            existing.context = context
            changed = True
        return changed, existing.id
    sent = StandaloneSentence(
        user_id=current_user.id,
        text=text,
        translation=translation,
        structure=structure,
        context=context,
        created_at=date.today().isoformat(),
    )
    db.session.add(sent)
    db.session.flush()
    return True, sent.id


def _paragraph_analysis(text: str) -> dict:
    words = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", text or "")
    sentences = [
        s.strip() for s in re.split(r"(?<=[.!?])\s+", (text or "").strip())
        if s.strip()
    ]
    candidates = []
    seen = set()
    for word in words:
        w = word.lower().strip("'")
        if len(w) < 4 or w in _MOBILE_STOP_WORDS or w in seen:
            continue
        seen.add(w)
        phonetic, def_en, def_zh = _lookup(w)
        if def_zh or def_en:
            candidates.append({
                "word": w,
                "phonetic": phonetic,
                "def_zh": def_zh,
                "def_en": def_en,
            })
        if len(candidates) >= 12:
            break

    analysis = [
        "## Quick Analysis",
        f"- Length: {len(words)} words across {len(sentences) or 1} sentence(s).",
        "- Main use: save the paragraph, identify useful vocabulary, and review sentence-level meaning.",
    ]
    if candidates:
        analysis.append("")
        analysis.append("## Vocabulary To Notice")
        for item in candidates[:8]:
            gloss = item["def_zh"] or item["def_en"] or ""
            analysis.append(f"- **{item['word']}**: {gloss.splitlines()[0][:100]}")
    if sentences:
        analysis.append("")
        analysis.append("## Sentence Breakdown")
        for idx, sent in enumerate(sentences[:5], 1):
            analysis.append(f"{idx}. {sent}")
    analysis.append("")
    analysis.append("Note: this is the cloud fallback analysis. Add an LLM key later for deeper explanation.")
    return {"analysis": "\n".join(analysis), "vocab_words": candidates, "sentences": sentences}


@api_bp.route("/api/import/parse", methods=["POST"])
@login_required
def api_import_parse():
    data = request.get_json() or {}
    text = data.get("text", "")
    words = _extract_words_from_text(text)
    results = []
    for w in words:
        phonetic, def_en, def_zh = _lookup(w)
        if not def_zh and not def_en:
            continue
        exists = Word.query.filter_by(user_id=current_user.id, word=w).first() is not None
        results.append({
            "word": w, "phonetic": phonetic,
            "def_zh": def_zh, "def_en": def_en, "exists": exists,
        })
    return jsonify(results)


@api_bp.route("/api/import", methods=["POST"])
@login_required
def api_import():
    data = request.get_json() or {}
    words = data.get("words", [])
    imported = 0
    skipped = 0

    for w in words:
        is_new, saved_word = _save_word_for_user(w)
        if not saved_word:
            continue
        if is_new:
            imported += 1
        else:
            skipped += 1

    db.session.commit()
    return jsonify({"imported": imported, "skipped": skipped})


@api_bp.route("/api/analyze-paragraph", methods=["POST"])
@login_required
def api_analyze_paragraph():
    data = request.get_json() or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "No paragraph"}), 400
    result = _paragraph_analysis(text)

    saved_words = []
    for item in result["vocab_words"]:
        is_new, saved_word = _save_word_for_user(item["word"])
        if saved_word:
            saved_words.append({"word": saved_word, "is_new": is_new})

    _paragraph_changed, paragraph_id = _save_standalone_for_user(
        text,
        structure="Paragraph analysis note\n\n" + result["analysis"],
        context=data.get("context", "Paragraph Analysis"),
    )

    saved_sentences = []
    for sentence in result["sentences"][:8]:
        _changed, sid = _save_standalone_for_user(
            sentence,
            structure="Sentence from paragraph analysis",
            context=data.get("context", "Paragraph Analysis"),
        )
        if sid is not None:
            saved_sentences.append({"id": sid, "text": sentence})

    db.session.commit()
    return jsonify({
        "analysis": result["analysis"],
        "saved_words": saved_words,
        "paragraph_id": paragraph_id,
        "saved_sentences": saved_sentences,
        "sentences": [{"en": s, "zh": "", "analysis": ""} for s in result["sentences"]],
    })


@api_bp.route("/api/mobile/sync", methods=["POST"])
@login_required
def api_mobile_sync():
    data = request.get_json() or {}
    items = data.get("items") or []
    results = []

    for item in items:
        kind = item.get("type")
        payload = item.get("payload") or {}
        client_id = item.get("id")
        try:
            if kind == "word":
                is_new, saved_word = _save_word_for_user(payload.get("word", ""))
                results.append({"id": client_id, "ok": bool(saved_word), "new": is_new, "word": saved_word})
            elif kind == "sentence":
                text = payload.get("text", "")
                count = len(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", text))
                structure = payload.get("structure") or (
                    "Captured phrase (mobile cloud)"
                    if count <= 6 and not text.rstrip().endswith((".", "!", "?"))
                    else "Captured sentence (mobile cloud)"
                )
                changed, sid = _save_standalone_for_user(
                    text,
                    translation=payload.get("translation", ""),
                    structure=structure,
                    context=payload.get("context", "Mobile"),
                )
                results.append({"id": client_id, "ok": sid is not None, "new": changed, "sentence_id": sid})
            elif kind == "paragraph":
                text = payload.get("text", "")
                analysis = _paragraph_analysis(text)
                saved_words = []
                for word in analysis["vocab_words"]:
                    is_new, saved_word = _save_word_for_user(word["word"])
                    if saved_word:
                        saved_words.append({"word": saved_word, "is_new": is_new})
                _changed, paragraph_id = _save_standalone_for_user(
                    text,
                    structure="Paragraph analysis note\n\n" + analysis["analysis"],
                    context=payload.get("context", "Mobile Paragraph Analysis"),
                )
                saved_sentences = []
                for sentence in analysis["sentences"][:8]:
                    _sent_changed, sid = _save_standalone_for_user(
                        sentence,
                        structure="Sentence from paragraph analysis",
                        context=payload.get("context", "Mobile Paragraph Analysis"),
                    )
                    if sid is not None:
                        saved_sentences.append({"id": sid, "text": sentence})
                results.append({
                    "id": client_id,
                    "ok": True,
                    "analysis": analysis["analysis"],
                    "saved_words": saved_words,
                    "paragraph_id": paragraph_id,
                    "saved_sentences": saved_sentences,
                })
            else:
                results.append({"id": client_id, "ok": False, "error": "Unknown item type"})
        except Exception as exc:
            results.append({"id": client_id, "ok": False, "error": str(exc)})

    db.session.commit()
    return jsonify({"ok": True, "results": results})


# ── Shadow listening ─────────────────────────────────────────────────────────

_SHADOW_STOP_WORDS = frozenset(
    "the a an is are was were been have has had and or but in on at to for of "
    "with about that this it they he she we you i my his her its our their "
    "do does did will would can could should may might shall not no by from "
    "as if so than be am there here when what who how which where".split()
)
_SHADOW_COMMON_WORDS = None


def _shadow_lemmatize(word: str) -> str:
    word = (word or "").lower()
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 4 and word.endswith("ed"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s"):
        return word[:-1]
    return word


def _get_shadow_common_words() -> set[str]:
    global _SHADOW_COMMON_WORDS
    if _SHADOW_COMMON_WORDS is not None:
        return _SHADOW_COMMON_WORDS
    try:
        rows = DictEntry.query.filter(
            db.func.length(DictEntry.word) <= 6,
            ~DictEntry.word.contains("-"),
        ).limit(5000).all()
        _SHADOW_COMMON_WORDS = {r.word.lower() for r in rows} | _SHADOW_STOP_WORDS
    except Exception:
        _SHADOW_COMMON_WORDS = set(_SHADOW_STOP_WORDS)
    return _SHADOW_COMMON_WORDS


def _extract_video_id(url: str) -> str | None:
    m = re.search(
        r"(?:youtube\.com/watch\?.*v=|youtu\.be/|youtube\.com/embed/)([A-Za-z0-9_-]{11})",
        url or "",
    )
    return m.group(1) if m else None


def _fetch_youtube_transcript(url: str) -> list[dict]:
    video_id = _extract_video_id(url)
    if not video_id:
        raise ValueError("Invalid YouTube URL")
    from youtube_transcript_api import YouTubeTranscriptApi
    ytt = YouTubeTranscriptApi()
    snippets = ytt.fetch(video_id)
    return [{"text": s.text, "start": s.start, "duration": s.duration} for s in snippets]


def _build_segments_with_words(snippets: list[dict]) -> list[dict]:
    common = _get_shadow_common_words()
    segments = []
    for i, snip in enumerate(snippets):
        snip_start = float(snip["start"])
        snip_dur = float(snip.get("duration") or 0)
        raw_text = re.sub(r"\s+", " ", snip.get("text", "")).strip()
        if not raw_text:
            continue
        toks = raw_text.split()
        words = []
        for ti, raw in enumerate(toks):
            norm = re.sub(r"[^a-z']", "", raw.lower()).strip("'")
            w_start = snip_start + (ti / max(len(toks), 1)) * snip_dur
            lemma = _shadow_lemmatize(norm) if norm else norm
            is_stop = (not norm) or (norm in _SHADOW_STOP_WORDS)
            is_hard = bool(norm) and not is_stop and norm not in common and lemma not in common
            words.append({
                "raw": raw,
                "norm": norm,
                "start": round(w_start, 2),
                "is_stop": is_stop,
                "is_hard": is_hard,
            })
        if words:
            seg_end = snippets[i + 1]["start"] if i + 1 < len(snippets) else snip_start + snip_dur
            segments.append({
                "start": round(snip_start, 1),
                "end": round(seg_end, 1),
                "text": raw_text,
                "words": words,
            })
    return segments


def _shadow_fuzzy_lookup(guess: str, limit: int = 3) -> list[tuple[str, float, str, str, str]]:
    guess = (guess or "").strip().lower()
    if not guess:
        return []
    rows = DictEntry.query.filter(
        db.func.lower(DictEntry.word).like(f"{guess[:12]}%")
    ).limit(limit).all()
    return [(r.word, 1.0, r.phonetic or "", r.definition_en or "", r.definition_zh or "") for r in rows]


def _annotate_chunk(chunk: str, user_keywords: list[str]) -> dict:
    common = _get_shadow_common_words()
    kw_set: set[str] = set()
    for kw in user_keywords or []:
        kw = (kw or "").strip().lower()
        if not kw:
            continue
        if kw.startswith("?") and len(kw) > 1:
            guess = kw[1:]
            matches = _shadow_fuzzy_lookup(guess, limit=1)
            resolved = matches[0][0].lower() if matches else guess
            kw_set.add(resolved)
            kw_set.add(_shadow_lemmatize(resolved))
        else:
            kw_set.add(kw)
            kw_set.add(_shadow_lemmatize(kw))

    tokens = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?|[,.;:!?]", chunk or "")
    words = []
    hard_words = []
    hard_seen = set()
    for tok in tokens:
        if not re.match(r"[A-Za-z]", tok):
            words.append({"text": tok, "type": "punct"})
            continue
        wl = tok.lower()
        lemma = _shadow_lemmatize(wl)
        is_stop = wl in _SHADOW_STOP_WORDS
        is_matched = wl in kw_set or lemma in kw_set
        is_hard = not is_stop and wl not in common and lemma not in common
        wtype = "stop" if is_stop else ("hit" if is_matched else ("hard" if is_hard else "normal"))
        words.append({"text": tok, "type": wtype})
        if is_hard and wl not in hard_seen:
            hard_seen.add(wl)
            phonetic, def_en, def_zh = _lookup(wl)
            hard_words.append({
                "word": wl,
                "phonetic": phonetic,
                "def_zh": (def_zh or "").splitlines()[0] if def_zh else "",
                "def_en": (def_en or "").splitlines()[0] if def_en else "",
            })

    return {"words": words, "translation": "", "hard_words": hard_words}


@api_bp.route("/api/shadow/transcript", methods=["POST"])
@login_required
def api_shadow_fetch_transcript():
    data = request.get_json() or {}
    url = (data.get("url") or "").strip()
    text = (data.get("text") or "").strip()
    video_id = None
    title = "Untitled"
    channel = ""
    try:
        if url:
            video_id = _extract_video_id(url)
        if text:
            words = text.split()
            snippets = []
            for i in range(0, len(words), 20):
                snippets.append({
                    "text": " ".join(words[i:i + 20]),
                    "start": i * 0.5,
                    "duration": 10.0,
                })
            title = f"YouTube video ({video_id})" if video_id else "Manual transcript"
        elif url:
            if not video_id:
                raise ValueError("Invalid YouTube URL")
            try:
                snippets = _fetch_youtube_transcript(url)
            except Exception as exc:
                return jsonify({
                    "error": (
                        "YouTube blocked transcript fetching from the cloud server. "
                        "Paste the transcript manually to continue with the same video player."
                    ),
                    "detail": str(exc),
                    "video_id": video_id,
                    "title": f"YouTube video ({video_id})",
                    "fallback": "paste_transcript",
                }), 409
            title = f"YouTube video ({video_id})"
        else:
            return jsonify({"error": "Provide a URL or text"}), 400
        segments = _build_segments_with_words(snippets)
        duration = 0
        if snippets:
            last = snippets[-1]
            duration = round(float(last["start"]) + float(last.get("duration") or 0), 1)
    except Exception as exc:
        return jsonify({"error": str(exc), "video_id": video_id}), 400

    return jsonify({
        "segments": segments,
        "duration": duration,
        "video_id": video_id,
        "title": title,
        "channel": channel,
    })


@api_bp.route("/api/shadow/reveal", methods=["POST"])
@login_required
def api_shadow_reveal():
    data = request.get_json() or {}
    return jsonify(_annotate_chunk(data.get("chunk", ""), data.get("keywords", [])))


@api_bp.route("/api/shadow/domain-analysis", methods=["POST"])
@login_required
def api_shadow_domain_analysis():
    return jsonify({
        "error": "Domain analysis is not enabled on the cloud deployment yet. Set an OpenAI key before using this panel."
    }), 400


@api_bp.route("/api/shadow/fuzzy", methods=["POST"])
@login_required
def api_shadow_fuzzy():
    data = request.get_json() or {}
    guess = (data.get("guess") or "").strip()
    results = _shadow_fuzzy_lookup(guess, limit=3)
    return jsonify([
        {
            "word": w,
            "score": round(score, 2),
            "phonetic": phonetic,
            "def_zh": def_zh,
            "def_en": def_en,
        }
        for w, score, phonetic, def_en, def_zh in results
    ])


@api_bp.route("/api/shadow/save-word", methods=["POST"])
@login_required
def api_shadow_save_word():
    data = request.get_json() or {}
    word = (data.get("word") or "").strip().lower()
    if not word:
        return jsonify({"error": "No word"}), 400
    is_new, saved_word = _save_word_for_user(word)
    db.session.commit()
    return jsonify({"ok": bool(saved_word), "is_new": is_new})


@api_bp.route("/api/shadow/sessions")
@login_required
def api_shadow_sessions():
    return jsonify([])


@api_bp.route("/api/import/file", methods=["POST"])
@login_required
def api_import_file():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
    f = request.files["file"]
    name = (f.filename or "").lower()
    text = ""
    try:
        if name.endswith(".txt") or name.endswith(".csv"):
            text = f.read().decode("utf-8", errors="replace")
        elif name.endswith(".pdf"):
            import PyPDF2
            reader = PyPDF2.PdfReader(io.BytesIO(f.read()))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        elif name.endswith(".docx") or name.endswith(".doc"):
            import docx
            tmp_path = None
            try:
                with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
                    f.save(tmp)
                    tmp_path = tmp.name
                doc = docx.Document(tmp_path)
                text = "\n".join(p.text for p in doc.paragraphs)
            finally:
                if tmp_path:
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
        else:
            return jsonify({"error": "Unsupported file type. Use .txt, .pdf, .docx, or .csv"}), 400
    except Exception:
        return jsonify({"error": "Failed to read file"}), 400
    words = _extract_words_from_text(text)
    return jsonify({"words": words})


# ── Palace ────────���───────────────────────────────────────────────────────────

@api_bp.route("/api/palace")
@login_required
def api_palace():
    words = Word.query.filter_by(user_id=current_user.id).order_by(Word.created_at).all()
    result = []
    for i, w in enumerate(words):
        pos = w.palace_position
        x = pos.x if pos else 12 + ((i * 37 + 13) % 76)
        y = pos.y if pos else 10 + ((i * 53 + 7) % 78)
        result.append({
            "id": w.id, "word": w.word,
            "definition_zh": w.definition_zh, "phonetic": w.phonetic,
            "x": x, "y": y,
        })
    return jsonify(result)


@api_bp.route("/api/palace/<int:word_id>", methods=["POST"])
@login_required
def api_palace_save(word_id):
    Word.query.filter_by(id=word_id, user_id=current_user.id).first_or_404()
    data = request.get_json() or {}
    try:
        x = float(data.get("x", 50))
        y = float(data.get("y", 50))
    except (ValueError, TypeError):
        return jsonify({"ok": False}), 400
    today = date.today().isoformat()
    stmt = db.text(
        "INSERT INTO palace_positions (word_id, x, y, updated_at) "
        "VALUES (:wid, :x, :y, :d) "
        "ON CONFLICT (word_id) DO UPDATE SET x=:x, y=:y, updated_at=:d"
    )
    db.session.execute(stmt, {"wid": word_id, "x": x, "y": y, "d": today})
    db.session.commit()
    return jsonify({"ok": True})
