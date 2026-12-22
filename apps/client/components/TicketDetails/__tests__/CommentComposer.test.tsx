import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { CommentComposer } from "../CommentComposer";
import type { TicketDetail } from "../types";

const ticket: TicketDetail = {
  id: "t-1",
  title: "Broken VPN",
  isComplete: false,
};

describe("CommentComposer", () => {
  it("submits text via Send button and clears textarea on success", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn().mockResolvedValue({ commentSent: true, failedFiles: [] });

    render(
      <CommentComposer
        ticket={ticket}
        enterToSend={false}
        onEnterToSendChange={vi.fn()}
        onSend={onSend}
        onToggleComplete={vi.fn()}
        t={(k) => k}
      />
    );

    const textarea = screen.getByPlaceholderText("Write a message");
    const sendBtn = screen.getByRole("button", { name: "Send" });
    expect(sendBtn).toBeDisabled();

    await user.type(textarea, "Restarted the gateway");
    expect(sendBtn).toBeEnabled();
    await user.click(sendBtn);

    expect(onSend).toHaveBeenCalledWith("Restarted the gateway", []);
    expect(textarea).toHaveValue("");
  });

  it("retains comment text when onSend reports commentSent: false", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn().mockResolvedValue({ commentSent: false, failedFiles: [] });

    render(
      <CommentComposer
        ticket={ticket}
        enterToSend={true}
        onEnterToSendChange={vi.fn()}
        onSend={onSend}
        onToggleComplete={vi.fn()}
        t={(k) => k}
      />
    );

    const textarea = screen.getByPlaceholderText("Write a message");
    await user.type(textarea, "Should stay{Enter}");

    expect(onSend).toHaveBeenCalledWith("Should stay", []);
    expect(textarea).toHaveValue("Should stay");
  });

  it("toggles close/reopen button label based on ticket.isComplete", async () => {
    const user = userEvent.setup();
    const onToggle = vi.fn();

    render(
      <CommentComposer
        ticket={{ ...ticket, isComplete: true }}
        enterToSend={false}
        onEnterToSendChange={vi.fn()}
        onSend={vi.fn()}
        onToggleComplete={onToggle}
        t={(k) => k}
      />
    );

    await user.click(screen.getByRole("button", { name: "reopen_issue" }));
    expect(onToggle).toHaveBeenCalledTimes(1);
  });
});
