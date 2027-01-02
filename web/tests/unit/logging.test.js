import { SeverityNumber } from "@opentelemetry/api-logs";
import { describe, expect, test } from "vitest";
import { buildUncaughtErrorLogRecord, buildWsAbnormalCloseLogRecord } from "../../src/logging.js";

describe("buildUncaughtErrorLogRecord", () => {
  test("builds a record from an Error's name, message, and stack", () => {
    const error = new TypeError("boom");

    const record = buildUncaughtErrorLogRecord({
      message: "Uncaught TypeError: boom",
      filename: "https://example.test/app.js",
      lineno: 42,
      colno: 7,
      error,
    });

    expect(record).toEqual({
      severityNumber: SeverityNumber.ERROR,
      severityText: "ERROR",
      body: "Uncaught TypeError: boom",
      attributes: {
        "exception.type": "TypeError",
        "exception.message": "boom",
        "exception.stacktrace": error.stack,
        "code.file.path": "https://example.test/app.js",
        "code.line.number": 42,
        "code.column.number": 7,
      },
    });
  });

  test.each([
    {
      fallback: "the error's message",
      missing: "no top-level message",
      event: { error: new Error("only the error has a message") },
      body: "only the error has a message",
    },
    {
      fallback: "a generic body",
      missing: "neither message nor error",
      event: {},
      body: "Uncaught error",
    },
  ])("falls back to $fallback when given $missing", ({ event, body }) => {
    const record = buildUncaughtErrorLogRecord(event);

    expect(record.body).toBe(body);
  });

  test("omits attributes that have no value", () => {
    const record = buildUncaughtErrorLogRecord({ message: "plain message" });

    expect(record.attributes).toEqual({});
  });
});

describe("buildWsAbnormalCloseLogRecord", () => {
  test("builds an abnormal-close record with code and reason", () => {
    const record = buildWsAbnormalCloseLogRecord({
      url: "ws://localhost:8765",
      code: 1006,
      reason: "connection lost",
      wasClean: false,
    });

    expect(record).toEqual({
      severityNumber: SeverityNumber.ERROR,
      severityText: "ERROR",
      body: "WebSocket closed abnormally: code=1006, reason=connection lost",
      attributes: {
        "url.full": "ws://localhost:8765",
        "network.protocol.name": "websocket",
        "ws.close.code": 1006,
        "ws.close.reason": "connection lost",
        "ws.close.wasClean": false,
      },
    });
  });

  test("omits the reason attribute when the close carries none", () => {
    const record = buildWsAbnormalCloseLogRecord({
      url: "ws://localhost:8765",
      code: 1006,
      reason: "",
      wasClean: false,
    });

    expect(record).toEqual({
      severityNumber: SeverityNumber.ERROR,
      severityText: "ERROR",
      body: "WebSocket closed abnormally: code=1006",
      attributes: {
        "url.full": "ws://localhost:8765",
        "network.protocol.name": "websocket",
        "ws.close.code": 1006,
        "ws.close.wasClean": false,
      },
    });
  });
});
