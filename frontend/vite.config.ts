import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
export default defineConfig({
  base: "/app/",
  plugins: [vue()],
  server: {
    proxy: {
      "^/(auth|knowledge-bases|documents|jobs)/?": "http://127.0.0.1:8000",
    },
  },
});
