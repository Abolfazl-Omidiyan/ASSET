/** Pure request construction for Teacher Studio generation. */
export interface TeacherStudioGenerationInput {
  prompt: string;
  moduleType: string;
  level: string;
  gameType: string;
  listenLength: string;
  listenSubject: string;
}

export interface TeacherStudioGenerationRequest {
  prompt: string;
  module_type: string;
  level: string;
  length: string | null;
  subject: string | null;
  game_type: string | null;
}

export function shouldShowGameTypeSelector(moduleType: string): boolean {
  return moduleType === "game";
}

export function buildTeacherStudioGenerationRequest(
  input: TeacherStudioGenerationInput,
): TeacherStudioGenerationRequest {
  const { prompt, moduleType, level, gameType, listenLength, listenSubject } = input;
  return {
    prompt,
    module_type: moduleType,
    level,
    length:
      moduleType === "listening" || moduleType === "video"
        ? listenLength
        : null,
    subject:
      moduleType === "listening" ||
      moduleType === "reading" ||
      moduleType === "video"
        ? listenSubject
        : null,
    game_type: moduleType === "game" ? gameType : null,
  };
}
