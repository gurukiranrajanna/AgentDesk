import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";
import { FakeEventSource } from "./fakeEventSource";

// jsdom has no EventSource; every test gets a fake one it can drive.
beforeEach(() => FakeEventSource.install());
afterEach(() => cleanup());
