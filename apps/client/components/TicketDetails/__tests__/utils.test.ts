import { describe, expect, it } from "vitest";
import { ApiError } from "~lib/v2-api";
import {
  MAX_ATTACHMENT_BYTES,
  buildBusinessUnitOptions,
  checkAttachments,
  errorMessage,
  renderInlineMarkdown,
  toApiPriority,
} from "../utils";

describe("TicketDetails utils", () => {
  it("maps medium priority to normal for the v2 API", () => {
    expect(toApiPriority("medium")).toBe("normal");
    expect(toApiPriority("Medium")).toBe("normal");
    expect(toApiPriority("HIGH")).toBe("high");
  });

  it("flattens only active business units into Client / BU options", () => {
    const options = buildBusinessUnitOptions([
      {
        name: "Acme",
        businessUnits: [
          { id: "bu1", name: "Ops", active: true },
          { id: "bu2", name: "Legacy", active: false },
        ],
      },
    ]);
    expect(options).toEqual([{ id: "bu1", name: "Acme / Ops" }]);
  });

  it("rejects non-video files over 10 MB while exempting videos", () => {
    const small = { name: "note.txt", type: "text/plain", size: 1024 } as File;
    const hugePdf = { name: "big.pdf", type: "application/pdf", size: MAX_ATTACHMENT_BYTES + 1 } as File;
    const hugeVid = { name: "demo.mp4", type: "video/mp4", size: MAX_ATTACHMENT_BYTES * 3 } as File;

    const { accepted, rejected } = checkAttachments([small, hugePdf, hugeVid]);
    expect(accepted).toEqual([small, hugeVid]);
    expect(rejected).toHaveLength(1);
    expect(rejected[0].file).toBe(hugePdf);
  });

  it("extracts ApiError messages and falls back for unknown errors", () => {
    expect(errorMessage(new ApiError(403, "Forbidden by policy"), "fallback")).toBe("Forbidden by policy");
    expect(errorMessage(new Error("boom"), "fallback")).toBe("fallback");
  });

  it("escapes HTML and only renders storage-scoped markdown images", () => {
    expect(renderInlineMarkdown("<script>alert(1)</script>")).toBe(
      "&lt;script&gt;alert(1)&lt;/script&gt;"
    );
    expect(renderInlineMarkdown("![ok](/api/v2/storage/files/1/download)")).toContain("<img");
    expect(renderInlineMarkdown("![evil](https://evil.example/x.png)")).not.toContain("<img");
  });
});
