import { describe, expect, it } from "vitest";
import {
  reviewTextRegion, textLineRanges, type PdfRect, type PdfTextLine,
} from "@/features/chat/model/pdf-selection";

const base: PdfTextLine = {
  text: "计算 x", rect: [0.1, 0.2, 0.39, 0.23], review_rect: [0.09, 0.18, 0.41, 0.24],
};
const power: PdfTextLine = {
  text: "2", rect: [0.39, 0.19, 0.4, 0.21], review_rect: base.review_rect,
};

function rotate([x, y, right, bottom]: PdfRect): PdfRect {
  return [1 - bottom, x, 1 - y, right];
}

describe.each([0, 90, 180, 270])("原页旋转 %i 度的公式候选框", rotation => {
  const toPage = (box: PdfRect) => {
    for (let i = 0; i < rotation; i += 90) box = rotate(box);
    return box;
  };
  function suggest(rows: PdfTextLine[], selected = rows.length) {
    const lines = textLineRanges(rows.map(row => ({
      ...row, rect: toPage(row.rect),
      review_rect: row.review_rect && toPage(row.review_rect as PdfRect),
    })));
    return reviewTextRegion(lines, 0, lines[selected - 1].end);
  }

  it("窄栏缝不应让同行另一道题并入公式", () => {
    expect(suggest([base, { text: "右栏", rect: [0.42, 0.2, 0.67, 0.23] }])).toBeNull();
  });

  it("换栏时相邻行靠得近也应手动核对", () => {
    expect(suggest([base, { text: "右栏", rect: [0.415, 0.25, 0.67, 0.28] }])).toBeNull();
  });

  it("邻近文字处于建议框内时不应直接推荐", () => {
    expect(suggest([base, { text: "注", rect: [0.1, 0.18, 0.25, 0.197] }], 1)).toBeNull();
  });

  it("合并跨行矩形不能圈入未选注释", () => {
    expect(suggest([base,
      { text: "第二行", rect: [0.1, 0.25, 0.54, 0.28] },
      { text: "旁注", rect: [0.45, 0.2, 0.51, 0.23] },
    ], 2)).toBeNull();
  });

  it("单选底数也保留由服务端配对的指数，原图框不随页面旋转而丢失", () => {
    expect(suggest([base, power], 1)).toEqual(toPage(base.review_rect as PdfRect));
  });

  it("已配对的指数与底数可和同栏次行正常合并", () => {
    expect(suggest([base, power, { text: "求导", rect: [0.1, 0.25, 0.51, 0.28] }]))
      .toEqual(toPage([0.09, 0.18, 0.51, 0.28]));
  });

  it("只接触边缘的其他行不会遮掉核对入口", () => {
    expect(suggest([base, { text: "另题", rect: [0.41, 0.21, 0.71, 0.25] }], 1))
      .toEqual(toPage(base.review_rect as PdfRect));
  });
});
