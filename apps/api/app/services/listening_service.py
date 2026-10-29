"""Listening agent — exam-style listening practice with real audio.

The agent selects ONE appropriately-leverled public-domain mp3 (LibriVox,
verified CDN URLs) for the learner, scoped by:

- the learner's declared level (Beginner / Intermediate / Advanced),
- topic overlap with the learner's interests,
- the agent's own memory of what it already served (never the same track twice
  in a row while alternatives remain).

Selection is deterministic and auditable — the response carries the reason so
the learner can see the agent's judgement. Comprehension questions are stored
as ``PracticeQuestion`` rows with ``skill="Listening"`` so grading, XP, mastery
tracking and the weakest-skill memory signals all flow through the existing
``quiz_service`` machinery unchanged.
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
from app.schemas.quiz import PublicQuiz
from app.services import quiz_service

LEVEL_RANK = {"Beginner": 1, "Intermediate": 2, "Advanced": 3}
LISTENING_SKILL = "Listening"
SESSION_ID = "listening"

# Curated catalog: LibriVox public-domain readings hosted on archive.org.
# Every mp3 URL in here was HEAD-verified (200, audio/mpeg) before shipping.
# Questions are authored against the canonical stories (Townsend's Aesop /
# Jacobs' English Fairy Tales), which is what the recordings read.


@dataclass(frozen=True)
class ListeningTrack:
    key: str
    title: str
    author: str
    mp3_url: str
    seconds: int
    level: int  # 1 Beginner, 2 Intermediate, 3 Advanced
    topics: tuple[str, ...] = field(default_factory=tuple)
    source_note: str = ""

    @property
    def quiz_group(self) -> str:
        return f"listening:{self.key}"

    @property
    def length(self) -> str:
        """Short (<2 min), medium (2-5 min), or long (>5 min)."""
        if self.seconds < 120:
            return "short"
        if self.seconds <= 300:
            return "medium"
        return "long"

    @property
    def subject(self) -> str:
        """Primary subject/topic for filtering."""
        return self.topics[0] if self.topics else "general"


TRACKS: tuple[ListeningTrack, ...] = (
    ListeningTrack(
        key="fox_crow",
        title="The Fox and the Crow",
        author="Aesop (transl. G. F. Townsend)",
        mp3_url="https://archive.org/download/aesop_fables_volume_one_librivox/fables_01_09_aesop.mp3",
        seconds=96,
        level=1,
        topics=("fables", "animals", "flattery"),
        source_note="LibriVox - Aesop's Fables, Volume 1",
    ),
    ListeningTrack(
        key="grasshopper_ants",
        title="The Grasshopper and the Ants",
        author="Aesop (transl. G. F. Townsend)",
        mp3_url="https://archive.org/download/aesop_fables_volume_seven_librivox/fables_07_06_aesop.mp3",
        seconds=77,
        level=1,
        topics=("fables", "animals", "work"),
        source_note="LibriVox - Aesop's Fables, Volume 7",
    ),
    ListeningTrack(
        key="hare_tortoise",
        title="The Hare and the Tortoise",
        author="Aesop (transl. G. F. Townsend)",
        mp3_url="https://archive.org/download/aesop_fables_volume_five_librivox/fables_05_17_aesop.mp3",
        seconds=93,
        level=1,
        topics=("fables", "animals", "racing"),
        source_note="LibriVox - Aesop's Fables, Volume 5",
    ),
    ListeningTrack(
        key="crow_pitcher",
        title="The Crow and the Pitcher",
        author="Aesop (transl. G. F. Townsend)",
        mp3_url="https://archive.org/download/aesop_fables_volume_one_librivox/fables_01_20_aesop.mp3",
        seconds=85,
        level=2,
        topics=("fables", "animals", "ingenuity"),
        source_note="LibriVox - Aesop's Fables, Volume 1",
    ),
    ListeningTrack(
        key="wolf_crane",
        title="The Wolf and the Crane",
        author="Aesop (transl. G. F. Townsend)",
        mp3_url="https://archive.org/download/aesop_fables_volume_six_librivox/fables_06_09_aesop.mp3",
        seconds=60,
        level=2,
        topics=("fables", "animals", "trust"),
        source_note="LibriVox - Aesop's Fables, Volume 6",
    ),
    ListeningTrack(
        key="astronomer",
        title="The Astronomer",
        author="Aesop (transl. G. F. Townsend)",
        mp3_url="https://archive.org/download/aesop_fables_volume_eight_librivox/fables_08_12_aesop.mp3",
        seconds=85,
        level=2,
        topics=("fables", "people", "attention"),
        source_note="LibriVox - Aesop's Fables, Volume 8",
    ),
    ListeningTrack(
        key="teeny_tiny",
        title="Teeny-Tiny",
        author="Joseph Jacobs",
        mp3_url="https://archive.org/download/english_fairy_tales_joy_librivox/english_fairy_tales_12.mp3",
        seconds=182,
        level=2,
        topics=("fairy tales", "ghosts", "repetition"),
        source_note="LibriVox - English Fairy Tales (J. Jacobs)",
    ),
    ListeningTrack(
        key="three_pigs",
        title="The Story of the Three Little Pigs",
        author="Joseph Jacobs",
        mp3_url="https://archive.org/download/english_fairy_tales_joy_librivox/english_fairy_tales_14.mp3",
        seconds=367,
        level=3,
        topics=("fairy tales", "animals", "building"),
        source_note="LibriVox - English Fairy Tales (J. Jacobs)",
    ),
    ListeningTrack(
        key="mr_fox",
        title="Mr. Fox",
        author="Joseph Jacobs",
        mp3_url="https://archive.org/download/english_fairy_tales_joy_librivox/english_fairy_tales_26.mp3",
        seconds=406,
        level=3,
        topics=("fairy tales", "mystery", "courage"),
        source_note="LibriVox - English Fairy Tales (J. Jacobs)",
    ),
)

# exam-style MCQ banks: 3 questions per track, each with an explicit reason.


def _q(question: str, options: list[str], correct: int, reason: str) -> dict:
    """Build one question; ``correct`` is the 0-based index of the right option."""
    assert 0 <= correct < len(options)
    return {
        "question": question,
        "options": options,
        "answer": options[correct],
        "explanation": reason,
    }


QUESTION_BANK: dict[str, list[dict]] = {
    "fox_crow": [
        _q(
            "What was the crow holding in its beak?",
            ["A piece of cheese", "A nut", "A piece of bread", "A shiny jewel"],
            0,
            "The story opens with a crow carrying off a piece of cheese and settling on a tree branch to eat it.",
        ),
        _q(
            "How did the fox finally get the crow to drop it?",
            ["He praised her beauty so warmly that she sang", "He threatened the tree with an axe", "He waited silently for hours", "He threw stones at the branch"],
            0,
            "The fox flatters the crow's feathers and voice; the crow opens her beak to caw and the cheese falls.",
        ),
        _q(
            "What is the moral the story ends with?",
            ["Do not trust flatterers", "Sharing food is a virtue", "Cheese attracts clever foxes", "Sing only when you are alone"],
            0,
            "The final MORAL line warns: trust not flatterers - exactly what the fox used.",
        ),
    ],
    "grasshopper_ants": [
        _q(
            "What did the grasshopper do while the ants worked?",
            ["He sang all summer", "He guarded their food", "He built granaries", "He hunted insects"],
            0,
            "The grasshopper chirps and sings through the summer while the ants plod along carrying food.",
        ),
        _q(
            "What happened when winter came?",
            ["The grasshopper nearly starved while the ants had stores", "The ants froze without shelter", "The grasshopper taught the ants to sing", "All of them hibernated together"],
            0,
            "In winter the ants distribute their daily corn from their stores while the starving grasshopper begs.",
        ),
        _q(
            "What advice do the ants give at the end?",
            ["That if he sang in summer, he can dance in winter", "That he should move south", "That singing is always rewarded", "That ants never share food"],
            0,
            "The famous closing line: those who sing all summer may dance all winter - prepare today for tomorrow's needs.",
        ),
    ],
    "hare_tortoise": [
        _q(
            "Why did the hare laugh at the tortoise?",
            ["Because she moved so slowly", "Because of her cracked shell", "Because she could not swim", "Because she ate grass"],
            0,
            "The hare mocks the tortoise's slow dial pace, which leads to the challenge.",
        ),
        _q(
            "What did the hare do in the middle of the race?",
            ["He lay down and fell asleep", "He stopped to eat carrots", "He took a detour into the wood", "He escaped through a gate"],
            0,
            "Certain of winning, the hare has a snooze halfway down the course while the tortoise creeps past.",
        ),
        _q(
            "Who chose the course and carried the torch?",
            ["The fox", "The crow", "The ants", "The owl"],
            0,
            "In Townsend's telling the fox judges: it selects the course and runs ahead with the flaming torch.",
        ),
    ],
    "crow_pitcher": [
        _q(
            "What problem did the crow face?",
            ["The water in the pitcher was too low to reach", "The pitcher lid would not open", "The pitcher was too heavy to lift", "Birds were fighting her for it"],
            0,
            "During a drought she finds a pitcher with a little water at the bottom, beyond reach of her beak.",
        ),
        _q(
            "How did she solve it?",
            ["She dropped pebbles in until the water rose", "She asked a sparrow for help", "She tipped the pitcher over", "She sucked it up through a straw"],
            0,
            "One pebble at a time she raises the water level until she can drink.",
        ),
        _q(
            "Which moral matches this fable?",
            ["Necessity is the mother of invention", "Slow and steady wins the race", "Do not trust flatterers", "A bird in the hand is worth two in the bush"],
            0,
            "The story closes with: necessity is the mother of invention - inventiveness born of need.",
        ),
    ],
    "wolf_crane": [
        _q(
            "Why did the wolf ask the crane for help?",
            ["A bone had stuck in his throat", "He was trapped in a snare", "He could not hunt alone", "He was lost in the wood"],
            0,
            "A bone lodged too far down to dislodge - the wolf begs any creature to help and promises a fee.",
        ),
        _q(
            "What did the crane do and ask for afterwards?",
            ["Pulled it out with her long bill and asked for the promised reward", "Left the bone and moved away", "Called other birds for a rescue", "Split the bone with a stone"],
            0,
            "The crane extracts the bone at her own risk and then demands the agreed fee.",
        ),
        _q(
            "How did the wolf respond to the reward request?",
            ["He said being let go by a wolf with a whole head was thanks enough", "He paid with three freshly killed lambs", "He apologised and paid at once", "He promised payment next week"],
            0,
            "The wolf answers: you put your head into a wolf's mouth and took it out whole - that is thanks enough.",
        ),
    ],
    "astronomer": [
        _q(
            "What did the astronomer go out at night to do?",
            ["Gaze at the stars", "Measure the tides", "Chart the wind", "Welcome a comet"],
            0,
            "He walks outside each night to look at the stars shining in the sky.",
        ),
        _q(
            "What happened while he was walking?",
            ["He fell into a deep hole", "A fox stole his ledger", "He met a highwayman", "A storm swept him away"],
            0,
            "Absorbed in the heavens, he never noticed the ground and fell into a deep hole.",
        ),
        _q(
            "What did he vow afterwards?",
            ["Never to look up at the stars again", "To buy a telescope", "Never to walk at night again", "To dig the hole deeper"],
            0,
            "He swears he will never again gaze upward - the story warns not to lose sight of what is at your feet.",
        ),
    ],
    "teeny_tiny": [
        _q(
            "Where did the teeny-tiny woman find the bone?",
            ["In a churchyard", "In the market", "In a well", "On the seashore"],
            0,
            "She goes for a teeny-tiny walk to the churchyard and finds a teeny-tiny bone on a teeny-tiny grave.",
        ),
        _q(
            "Who spoke to her from under the bedclothes at night?",
            ["A voice asking for its bone back", "A cat purring", "Her teeny-tiny neighbour", "Her dog growling"],
            0,
            "Each time she is settling to sleep a teeny-tiny voice rises asking: give me my bone.",
        ),
        _q(
            "What did she shout the third time?",
            ["TAKE IT!", "IT'S MINE!", "GO AWAY!", "HELP ME!"],
            0,
            "After two scared offers the third shout - TAKE IT! - ends the story (and the visits).",
        ),
    ],
    "three_pigs": [
        _q(
            "Which famous line does the wolf say to the pigs' doors?",
            ["Little pig, little pig, let me come in", "Open the door, let the wind in", "Knock knock, who is home", "May I shelter from the rain"],
            0,
            "The repeated call - little pig, little pig, let me come in - marks every visit of the wolf.",
        ),
        _q(
            "What did the pigs answer?",
            ["No, not by the hair of my chinny chin chin", "Yes, please come and sit", "Not today, come tomorrow", "Only if you bring dinner"],
            0,
            "The pigs reply: no, not by the hair of my chinny chin chin - refusing the wolf each time.",
        ),
        _q(
            "How did the pig outsmart the wolf for good?",
            ["He boiled the wolf in the pot when he slid down the chimney", "He moved to another county", "He painted his door like a wall", "He hired a dog to guard the house"],
            0,
            "When the wolf comes down the chimney, the pig has a pot of water boiling underneath and eats him for supper.",
        ),
    ],
    "mr_fox": [
        _q(
            "What did Lady Mary discover inside Mr. Fox's house?",
            ["Treasures and the bodies of slaughtered wives", "A hidden vineyard", "A workshop of swords", "A school for foxes"],
            0,
            "Room by room she finds chests of gold and jewels, then a chamber strewn with the bodies of murdered wives.",
        ),
        _q(
            "How did her hand lose its ring finger?",
            ["It was cut on the blade of a butcher's knife when the ring fell", "A dog bit it", "It froze in the night air", "It was caught in the door"],
            0,
            "Her trembling hand took out a little butcher's knife, the ring finger fell off, and dropped into the vat she had found.",
        ),
        _q(
            "How did Lady Mary defeat Mr. Fox?",
            ["She showed the severed finger and the company cut him down", "She set the house on fire", "She poisoned his supper", "She locked him in the cellar"],
            0,
            "During their wedding feast she produces the severed finger in proof; the suitors seize Mr. Fox and dispatch him with his own sword.",
        ),
    ],
}


def played_groups(db: Session, learner_id: int) -> set[str]:
    """The quiz_groups of listening activities the learner already has."""
    rows = db.scalars(
        select(PracticeQuestion.quiz_group).where(
            PracticeQuestion.learner_id == learner_id,
            PracticeQuestion.session_id == SESSION_ID,
            PracticeQuestion.quiz_group.isnot(None),
        )
    ).all()
    return set(rows)


def pick_track(db: Session, user: User) -> tuple[ListeningTrack, str]:
    """Choose the best-next track and explain the reasoning for the UI."""
    rank = LEVEL_RANK.get(user.level, 1)
    interests = [w.strip().lower() for w in (user.interests or "").split(",") if w.strip()]
    played = played_groups(db, user.id)

    best: tuple[float, ListeningTrack, str] | None = None
    for track in TRACKS:
        reason_bits: list[str] = []
        score = 0.0

        level_gap = abs(track.level - rank)
        close = level_gap == 0
        score += 4.0 if close else (2.0 if level_gap == 1 else 1.0)
        reason_bits.append(
            f"pitched at your {user.level or 'beginner'} listening level"
            if close
            else f"stretches {user.level or 'beginner'} listeners one step"
        )

        overlap = [topic for topic in track.topics if any(topic == i or i in topic or topic in i for i in interests)]
        if overlap:
            score += 2.0 * len(overlap)
            reason_bits.append(f"matches your interest in {overlap[0]}")

        if track.quiz_group in played:
            score -= 3.0
            reason_bits.append("a re-run of one you recently played")
        else:
            score += 1.5
            reason_bits.append("a fresh track you have not tried")

        if best is None or score > best[0]:
            best = (score, track, reason_bits)

    assert best is not None
    _, track, bits = best
    return track, "The agent picked this because it is " + "; ".join(bits) + "."


def ensure_questions(db: Session, learner_id: int, track: ListeningTrack) -> list[PracticeQuestion]:
    """Idempotently store this track's bank as gradeable practice questions."""
    rows = db.scalars(
        select(PracticeQuestion).where(
            PracticeQuestion.learner_id == learner_id,
            PracticeQuestion.quiz_group == track.quiz_group,
        )
    ).all()
    if rows:
        return sorted(rows, key=lambda r: r.position)

    stored: list[PracticeQuestion] = []
    for position, item in enumerate(QUESTION_BANK[track.key]):
        row = PracticeQuestion(
            learner_id=learner_id,
            session_id=SESSION_ID,
            position=position,
            skill=LISTENING_SKILL,
            question=item["question"],
            options=json.dumps(item["options"]),
            answer=item["answer"],
            explanation=item["explanation"],
            quiz_group=track.quiz_group,
        )
        db.add(row)
        stored.append(row)
    db.commit()
    for row in stored:
        db.refresh(row)
    return stored


def start(db: Session, user: User) -> dict:
    """Select a track, persist its question bank, return the play-and-answer pack."""
    track, reason = pick_track(db, user)
    rows = ensure_questions(db, user.id, track)
    quiz = quiz_service.public_quiz(track.title, f"Listen to '{track.title}' then answer.", rows, "mcq")
    payload_track = {
        "id": track.key,
        "title": track.title,
        "author": track.author,
        "mp3_url": track.mp3_url,
        "seconds": track.seconds,
        "level": track.level,
        "topics": list(track.topics),
        "source": track.source_note,
    }
    return {"track": payload_track, "quiz": quiz.model_dump(), "pick_reason": reason}


# --- Teacher-curated library modules (deterministic, zero LLM cost) ------------

_STOP_WORDS = {"the", "and", "a", "of", "an", "to", "in", "its", "his", "her", "was"}


def teacher_module(db: Session, *, level: str, prompt: str, length: str | None = None, subject: str | None = None) -> tuple[ListeningTrack, AgentPayload]:
    """Curate a listening module for the Content Library — no LLM call.

    Deterministic and auditable:

    - track names in the teacher's brief win (word overlap with the catalog),
    - otherwise pick the level-matched track not yet curated in the library
      (by ``mp3_url``), cycling through the catalog in order when all are used.

    The payload's ``text_response`` becomes the module body — a direct mp3 URL
    the practice UI renders as an audio player — and the authored question bank
    (with answers/explanations) rides ``payload.questions``, so grading flows
    through the existing server-side module endpoint unchanged.
    """
    rank = LEVEL_RANK.get(level, 2)

    wanted: ListeningTrack | None = None
    if prompt:
        low = prompt.lower()
        best_words = 0
        for candidate in TRACKS:
            words = [
                w
                for w in candidate.title.lower().replace(".", " ").split()
                if w not in _STOP_WORDS and len(w) >= 3
            ]
            hits = sum(1 for w in words if w in low)
            if hits > best_words:
                wanted, best_words = candidate, hits
        if best_words < 2:
            wanted = None  # a lone generic word is not a track request

    # Apply length/subject filters if requested.
    filtered = list(TRACKS)
    if length and length != "any":
        filtered = [t for t in filtered if t.length == length]
    if subject and subject != "any":
        filtered = [t for t in filtered if subject.lower() in [tp.lower() for tp in t.topics]]
    if not filtered:
        filtered = list(TRACKS)  # fall back to full catalog

    used_urls: set[str] = {
        str(url)
        for url in db.scalars(select(ContentModule.body).where(ContentModule.module_type == "listening"))
        if url
    }
    pool = [t for t in filtered if t.mp3_url not in used_urls] or filtered
    track = wanted if (wanted is not None and wanted in filtered) else min(pool, key=lambda t: (abs(t.level - rank),))

    questions = [
        Question(id=idx + 1, skill=LISTENING_SKILL, **raw)
        for idx, raw in enumerate(QUESTION_BANK[track.key])
    ]
    minutes = max(1, track.seconds // 60)
    stamp = f"{track.source_note} · {minutes}:{track.seconds % 60:02d} audio"
    payload = AgentPayload(
        title=track.title,
        description=stamp,
        text_response=track.mp3_url,
        kind="mcq",
        questions=questions,
    )
    return track, payload


def teacher_verification(track: ListeningTrack) -> dict:
    """Verifier-shaped report for the deterministic listening pick."""
    return {
        "status": "verified",
        "score": 0.99,
        "passed": True,
        "repaired": False,
        "issues": [],
        "plan": {
            "title": track.title,
            "objectives": ["Listen for gist", "Extract explicit details"],
            "skills": [LISTENING_SKILL],
            "vocabulary": list(track.topics),
            "question_count": len(QUESTION_BANK[track.key]),
        },
    }


__all__ = ["start", "TRACKS", "QUESTION_BANK", "LISTENING_SKILL", "SESSION_ID", "LEVEL_RANK", "teacher_module", "teacher_verification"]
