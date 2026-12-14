import "dotenv/config";
import express from "express";

const app = express();
app.use(express.json());

app.get("/health", (_request, response) => {
  response.json({ service: "task2_inbox_agent", status: "ok" });
});

const port = Number(process.env.PORT ?? 3002);
app.listen(port, "0.0.0.0", () => {
  console.log(`Inbox Agent listening on http://localhost:${port}`);
});