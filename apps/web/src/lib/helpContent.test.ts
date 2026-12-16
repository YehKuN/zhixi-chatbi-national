import { describe, expect, it } from "vitest";

import { HELP_ENTRIES, findHelpEntry, searchHelp } from "./helpContent";

describe("helpContent", () => {
  it("matches the current module by exact path", () => {
    expect(findHelpEntry("/ask").module).toBe("智能问数");
    expect(findHelpEntry("/workspace?section=diagnosis").module).toBe("经营诊断");
  });

  it("falls back to the parent module for unknown sub paths", () => {
    expect(findHelpEntry("/datasources/ds_1").module).toBe("数据资产");
    expect(findHelpEntry("/unknown").module).toBe(HELP_ENTRIES[0].module);
  });

  it("filters entries by keyword", () => {
    expect(searchHelp("转化率").length).toBeGreaterThan(0);
    expect(searchHelp("不可能存在的关键词")).toEqual([]);
    expect(searchHelp("").length).toBe(HELP_ENTRIES.length);
  });
});
