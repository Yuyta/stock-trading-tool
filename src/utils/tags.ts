export const NOTE_MAX_LENGTH = 1000;
export const TAG_MAX_LENGTH = 20;
export const TAG_MAX_COUNT = 10;

/** 「決算, 打診買い #長期」のような入力をタグ配列にする（先頭の # は外し、重複は除く） */
export function parseTags(input: string): string[] {
  const tags: string[] = [];
  for (const raw of input.split(/[,、\s]+/)) {
    const tag = raw.replace(/^#+/, '').trim();
    if (tag && !tags.includes(tag)) tags.push(tag);
  }
  return tags;
}
