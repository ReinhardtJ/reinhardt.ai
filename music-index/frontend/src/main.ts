import { mount } from "svelte";
import App from "./App.svelte";
import { createApiClient } from "./lib/api/client";
import { appContext, MusicIndexApp } from "./lib/state/app.svelte";
import "./app.css";

mount(App, {
  target: document.body,
  context: appContext(new MusicIndexApp(createApiClient())),
});
