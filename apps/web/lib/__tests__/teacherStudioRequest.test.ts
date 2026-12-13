import { describe, expect, it } from "vitest";

import { PLAYABLE_GAMES } from "../playableGames";
import {
  buildTeacherStudioGenerationRequest,
  shouldShowGameTypeSelector,
} from "../teacherStudioRequest";

const base = {
  prompt: "Teach travel vocabulary",
  moduleType: "game",
  level: "Intermediate",
  gameType: PLAYABLE_GAMES[0].id,
  listenLength: "short",
  listenSubject: "travel",
};

describe("Teacher Studio request construction", () => {
  it("shows the mini-game selector only for game format", () => {
    expect(shouldShowGameTypeSelector("game")).toBe(true);
    for (const moduleType of ["quiz", "lesson", "reading", "listening", "video", "flashcard", "mini_app"]) {
      expect(shouldShowGameTypeSelector(moduleType)).toBe(false);
    }
  });

  it.each(PLAYABLE_GAMES.map((game) => game.id))(
    "includes selected game %s",
    (gameType) => {
      const request = buildTeacherStudioGenerationRequest({ ...base, gameType });
      expect(request.game_type).toBe(gameType);
      expect(request.prompt).toBe(base.prompt);
      expect(request.level).toBe(base.level);
      expect(request.module_type).toBe("game");
    },
  );

  it("uses the newly selected game rather than a stale value", () => {
    const first = buildTeacherStudioGenerationRequest({
      ...base,
      gameType: "vocab.word_matching",
    });
    const second = buildTeacherStudioGenerationRequest({
      ...base,
      gameType: "grammar.sentence_builder",
    });
    expect(first.game_type).toBe("vocab.word_matching");
    expect(second.game_type).toBe("grammar.sentence_builder");
  });

  it("sends null after switching to a non-game format", () => {
    const request = buildTeacherStudioGenerationRequest({
      ...base,
      moduleType: "quiz",
    });
    expect(request.game_type).toBeNull();
  });

  it("preserves listening filters only for compatible formats", () => {
    expect(
      buildTeacherStudioGenerationRequest({
        ...base,
        moduleType: "listening",
      }),
    ).toMatchObject({ length: "short", subject: "travel" });

    expect(
      buildTeacherStudioGenerationRequest({
        ...base,
        moduleType: "reading",
      }),
    ).toMatchObject({ length: null, subject: "travel" });

    expect(
      buildTeacherStudioGenerationRequest({
        ...base,
        moduleType: "game",
      }),
    ).toMatchObject({ length: null, subject: null });
  });
});
