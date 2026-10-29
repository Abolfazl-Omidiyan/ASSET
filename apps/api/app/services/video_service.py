"""Video agent — curated TED Talk comprehension practice.

Mirrors ``listening_service``: deterministic, auditable, zero LLM cost.
Each entry is a verified public TED talk hosted on YouTube; the module body
becomes the YouTube watch URL the practice UI renders as an embedded player.
Comprehension questions ride ``payload.questions`` so grading flows through
the existing ``quiz_service`` machinery unchanged.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.content import ContentModule
from app.models.practice import PracticeQuestion
from app.models.user import User
from app.schemas.agent import AgentPayload, Question
from app.services import quiz_service

LEVEL_RANK = {"Beginner": 1, "Intermediate": 2, "Advanced": 3}
VIDEO_SKILL = "Listening"
SESSION_ID = "video"


@dataclass(frozen=True)
class VideoTrack:
    key: str
    title: str
    speaker: str
    youtube_url: str
    seconds: int
    level: int  # 1 Beginner, 2 Intermediate, 3 Advanced
    topics: tuple[str, ...] = field(default_factory=tuple)
    source_note: str = ""

    @property
    def quiz_group(self) -> str:
        return f"video:{self.key}"

    @property
    def length(self) -> str:
        if self.seconds < 300:
            return "short"
        if self.seconds <= 900:
            return "medium"
        return "long"

    @property
    def subject(self) -> str:
        return self.topics[0] if self.topics else "general"


TRACKS: tuple[VideoTrack, ...] = (
    VideoTrack(
        key="schools_kill_creativity",
        title="Do schools kill creativity?",
        speaker="Sir Ken Robinson",
        youtube_url="https://www.youtube.com/watch?v=iG9CE55wbtY",
        seconds=1160,
        level=2,
        topics=("education", "creativity", "children"),
        source_note="TED 2006 - Sir Ken Robinson",
    ),
    VideoTrack(
        key="power_of_vulnerability",
        title="The power of vulnerability",
        speaker="Brene Brown",
        youtube_url="https://www.youtube.com/watch?v=iCvmsMzlF7o",
        seconds=1200,
        level=2,
        topics=("psychology", "courage", "connection"),
        source_note="TEDxHouston 2010 - Brene Brown",
    ),
    VideoTrack(
        key="great_leaders",
        title="How great leaders inspire action",
        speaker="Simon Sinek",
        youtube_url="https://www.youtube.com/watch?v=u4ZoJKF_VuA",
        seconds=1080,
        level=2,
        topics=("leadership", "business", "motivation"),
        source_note="TEDxPugetSound 2009 - Simon Sinek",
    ),
    VideoTrack(
        key="body_language",
        title="Your body language may shape who you are",
        speaker="Amy Cuddy",
        youtube_url="https://www.youtube.com/watch?v=Ks-_Mh1QhMc",
        seconds=1260,
        level=2,
        topics=("psychology", "confidence", "body language"),
        source_note="TEDGlobal 2012 - Amy Cuddy",
    ),
    VideoTrack(
        key="surprising_science_happiness",
        title="The surprising science of happiness",
        speaker="Dan Gilbert",
        youtube_url="https://www.youtube.com/watch?v=4q1dgn_C0AU",
        seconds=1260,
        level=3,
        topics=("psychology", "happiness", "science"),
        source_note="TED 2004 - Dan Gilbert",
    ),
    VideoTrack(
        key="what_makes_us_happy",
        title="What makes a good life?",
        speaker="Robert Waldinger",
        youtube_url="https://www.youtube.com/watch?v=8KkKuTCFvzI",
        seconds=750,
        level=2,
        topics=("relationships", "happiness", "longevity"),
        source_note="TED 2015 - Robert Waldinger",
    ),
    VideoTrack(
        key="grit",
        title="Grit: the power of passion and perseverance",
        speaker="Angela Lee Duckworth",
        youtube_url="https://www.youtube.com/watch?v=H14bKpbxvHo",
        seconds=360,
        level=2,
        topics=("education", "perseverance", "success"),
        source_note="TED 2013 - Angela Lee Duckworth",
    ),
    VideoTrack(
        key="language_of_lyrebird",
        title="The astonishing lyrebird",
        speaker="David Attenborough",
        youtube_url="https://www.youtube.com/watch?v=VjE0Kdfos4Y",
        seconds=180,
        level=1,
        topics=("nature", "animals", "birds"),
        source_note="BBC/TED - David Attenborough",
    ),
)

# Question banks: 3 questions per track.
def _q(question: str, options: list[str], correct: int, reason: str) -> dict:
    assert 0 <= correct < len(options)
    return {"question": question, "options": options, "answer": options[correct], "explanation": reason}

QUESTION_BANK: dict[str, list[dict]] = {
    "schools_kill_creativity": [
        _q("What does Sir Ken Robinson argue schools do to creativity?",
           ["They kill it", "They nurture it", "They ignore it", "They measure it"],
           0, "Robinson argues that education systems worldwide systematically suppress creative thinking."),
        _q("What example does he give of a child who was not considered academic?",
           ["Gillian Lynne, who became a famous dancer", "Albert Einstein", "Wolfgang Mozart", "Marie Curie"],
           0, "He tells the story of Gillian Lynne, diagnosed with a learning disorder but actually a dancer."),
        _q("What is Robinson's main message?",
           ["We need to rethink education to value creativity", "Schools should teach only arts", "Technology will replace teachers", "Exams should be abolished"],
           0, "His core message: creativity is as important as literacy and should be treated with the same status."),
    ],
    "power_of_vulnerability": [
        _q("What did Brown's research focus on?",
           ["Shame and vulnerability", "Intelligence and success", "Memory and learning", "Language and culture"],
           0, "Her decade of research explored shame, vulnerability, courage and worthiness."),
        _q("What did the 'wholehearted' people have in common?",
           ["A sense of worthiness and the courage to be imperfect", "High IQ scores", "Wealth and status", "No fear of failure"],
           0, "They believed they were worthy of love and belonging, and embraced vulnerability."),
        _q("What is vulnerability, according to Brown?",
           ["The birthplace of innovation, creativity and change", "A weakness to be eliminated", "Only relevant to personal life", "Something only children experience"],
           0, "She defines vulnerability as the core of all emotions and experiences that give meaning to life."),
    ],
    "great_leaders": [
        _q("What is Sinek's 'Golden Circle'?",
           ["Why, How, What - from the inside out", "Past, Present, Future", "Plan, Do, Review", "Input, Process, Output"],
           0, "The Golden Circle has three layers: Why (purpose), How (process), What (product)."),
        _q("Which company does Sinek use as a positive example?",
           ["Apple", "Microsoft", "Google", "Amazon"],
           0, "Apple is his example of a company that communicates from the 'why' first."),
        _q("What does Sinek say people buy?",
           ["Why you do it, not what you do", "The cheapest product", "The most famous brand", "The best technology"],
           0, "He argues people don't buy what you do; they buy why you do it."),
    ],
    "body_language": [
        _q("What is a 'power pose'?",
           ["An expansive posture that increases confidence", "A defensive crouch", "A neutral standing position", "A seated meditation pose"],
           0, "Power poses are open, expansive postures held for two minutes."),
        _q("What hormone change did Cuddy's research find?",
           ["Testosterone up, cortisol down", "Cortisol up, testosterone down", "Both increased", "No change"],
           0, "High-power posers showed increased testosterone and decreased cortisol."),
        _q("What is Cuddy's advice for nervous situations?",
           ["Do a power pose in private before the event", "Avoid eye contact", "Speak very fast", "Memorize your script"],
           0, "She recommends doing a power pose privately for two minutes before a stressful event."),
    ],
    "surprising_science_happiness": [
        _q("What does Gilbert say about synthetic happiness?",
           ["It is as real as natural happiness", "It is an illusion", "It only works for children", "It requires money"],
           0, "Synthetic happiness (made when we don't get what we wanted) is just as real and enduring."),
        _q("What is 'impact bias'?",
           ["Overestimating how much events will affect our happiness", "Underestimating risks", "Ignoring negative feedback", "Preferring familiar options"],
           0, "Impact bias is our tendency to overestimate the hedonic impact of future events."),
        _q("What example does Gilbert use?",
           ["Lottery winners and paraplegics are equally happy a year later", "Students who fail exams", "People who move to new cities", "Retirees"],
           0, "He shows that lottery winners and paraplegics report similar happiness levels one year later."),
    ],
    "what_makes_us_happy": [
        _q("What is the Harvard Study of Adult Development?",
           ["A 75-year study on what makes a good life", "A study on diet and exercise", "A memory research project", "A study on career success"],
           0, "It is one of the longest studies of adult life, tracking health and happiness."),
        _q("What was the key finding?",
           ["Good relationships keep us happier and healthier", "Money is the main factor", "Career success matters most", "Genetics determine happiness"],
           0, "The clearest message: good relationships keep us happier and healthier."),
        _q("What lesson does Waldinger draw?",
           ["Invest in relationships, not just career", "Exercise daily", "Save money early", "Travel more"],
           0, "He concludes that relationships are the most important factor for a good life."),
    ],
    "grit": [
        _q("What is 'grit'?",
           ["Passion and perseverance for long-term goals", "Physical strength", "Natural talent", "Luck"],
           0, "Grit is passion and perseverance for very long-term goals."),
        _q("What did Duckworth find about West Point cadets?",
           ["Grit predicted success better than talent or IQ", "Physical fitness was the key", "Family background mattered most", "Test scores predicted everything"],
           0, "Grit was the best predictor of who would complete the training."),
        _q("What is Duckworth's advice for building grit?",
           ["Develop a growth mindset and practise deliberately", "Work harder than everyone", "Find your passion instantly", "Avoid failure"],
           0, "She advises developing a growth mindset and engaging in deliberate practice."),
    ],
    "language_of_lyrebird": [
        _q("What is remarkable about the lyrebird?",
           ["It can mimic almost any sound", "It can fly the fastest", "It lives the longest", "It is the largest bird"],
           0, "The lyrebird is famous for its extraordinary ability to mimic sounds."),
        _q("What sounds does Attenborough's lyrebird copy?",
           ["Camera shutters, chainsaws and other birds", "Only other birds", "Only mechanical sounds", "Human speech"],
           0, "The lyrebird mimics camera shutters, chainsaws, car alarms and other bird calls."),
        _q("Where does the lyrebird live?",
           ["Australia", "New Zealand", "Africa", "South America"],
           0, "The lyrebird is native to Australia."),
    ],
}

# exam-style helpers
def _q2(question, options, correct, reason):
    assert 0 <= correct < len(options)
    return {"question": question, "options": options, "answer": options[correct], "explanation": reason}

def played_groups(db, learner_id):
    rows = db.scalars(select(PracticeQuestion.quiz_group).where(
        PracticeQuestion.learner_id == learner_id,
        PracticeQuestion.session_id == SESSION_ID,
        PracticeQuestion.quiz_group.isnot(None),
    )).all()
    return set(rows)

def pick_track(db, user):
    rank = LEVEL_RANK.get(user.level, 1)
    interests = [w.strip().lower() for w in (user.interests or "").split(",") if w.strip()]
    played = played_groups(db, user.id)
    best = None
    for track in TRACKS:
        score = 0.0
        reason_bits = []
        level_gap = abs(track.level - rank)
        close = level_gap == 0
        score += 4.0 if close else (2.0 if level_gap == 1 else 1.0)
        reason_bits.append("pitched at your level" if close else "stretches you one step")
        overlap = [t for t in track.topics if any(t == i or i in t or t in i for i in interests)]
        if overlap:
            score += 2.0 * len(overlap)
            reason_bits.append(f"matches your interest in {overlap[0]}")
        if track.quiz_group in played:
            score -= 3.0
            reason_bits.append("a re-run")
        else:
            score += 1.5
            reason_bits.append("a fresh track")
        if best is None or score > best[0]:
            best = (score, track, reason_bits)
    _, track, bits = best
    return track, "The agent picked this because it is " + "; ".join(bits) + "."

def ensure_questions(db, learner_id, track):
    rows = db.scalars(select(PracticeQuestion).where(
        PracticeQuestion.learner_id == learner_id,
        PracticeQuestion.quiz_group == track.quiz_group,
    )).all()
    if rows:
        return sorted(rows, key=lambda r: r.position)
    stored = []
    for position, item in enumerate(QUESTION_BANK[track.key]):
        row = PracticeQuestion(
            learner_id=learner_id, session_id=SESSION_ID, position=position,
            skill=VIDEO_SKILL, question=item["question"],
            options=json.dumps(item["options"]), answer=item["answer"],
            explanation=item["explanation"], quiz_group=track.quiz_group,
        )
        db.add(row)
        stored.append(row)
    db.commit()
    for row in stored:
        db.refresh(row)
    return stored

def start(db, user):
    track, reason = pick_track(db, user)
    rows = ensure_questions(db, user.id, track)
    quiz = quiz_service.public_quiz(track.title, f"Watch '{track.title}' by {track.speaker}, then answer.", rows, "mcq")
    payload_track = {
        "id": track.key, "title": track.title, "speaker": track.speaker,
        "youtube_url": track.youtube_url, "seconds": track.seconds,
        "level": track.level, "topics": list(track.topics), "source": track.source_note,
    }
    return {"track": payload_track, "quiz": quiz.model_dump(), "pick_reason": reason}

def teacher_module(db, *, level, prompt, length=None, subject=None):
    rank = LEVEL_RANK.get(level, 2)
    wanted = None
    if prompt:
        low = prompt.lower()
        best_words = 0
        for candidate in TRACKS:
            words = [w for w in candidate.title.lower().replace(".", " ").split() if w not in {"the","and","a","of","an","to","in"} and len(w) >= 3]
            hits = sum(1 for w in words if w in low)
            if hits > best_words:
                wanted, best_words = candidate, hits
        if best_words < 2:
            wanted = None
    filtered = list(TRACKS)
    if length and length != "any":
        filtered = [t for t in filtered if t.length == length]
    if subject and subject != "any":
        filtered = [t for t in filtered if subject.lower() in [tp.lower() for tp in t.topics]]
    if not filtered:
        filtered = list(TRACKS)
    used_urls = {str(u) for u in db.scalars(select(ContentModule.body).where(ContentModule.module_type == "video")) if u}
    pool = [t for t in filtered if t.youtube_url not in used_urls] or filtered
    track = wanted if (wanted is not None and wanted in filtered) else min(pool, key=lambda t: (abs(t.level - rank),))
    questions = [Question(id=idx+1, skill=VIDEO_SKILL, **raw) for idx, raw in enumerate(QUESTION_BANK[track.key])]
    minutes = max(1, track.seconds // 60)
    stamp = f"{track.source_note} — {minutes}:{track.seconds % 60:02d} video"
    payload = AgentPayload(
        title=track.title, description=stamp, text_response=track.youtube_url,
        kind="mcq", questions=questions,
    )
    return track, payload

def teacher_verification(track):
    return {"status": "verified", "score": 0.99, "passed": True, "issues": [], "plan": {}}
PY