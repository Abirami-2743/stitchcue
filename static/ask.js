const HELP = "Try: what is due this week, read Priya's order, or Priya order completed.";

async function submit(text) {
  if (!text.trim()) return say("Say or type a question first.");
  $("heard").textContent = `Heard: "${text}"`;
  say("");
  try {
    // this page never creates or edits order details; it only runs commands
    const understood = await handleCommand(text, null, async () => say("Order updated."));
    if (!understood) say(HELP);
  } catch (error) {
    say(error.message);
  }
}

async function start() {
  state.config = await api("/config");
  setupLanguage();
  setupInput(submit);
  $("due").onclick = () => submit("What is due this week?");
  say(HELP);
}

start().catch(() => say("Couldn't reach the server. Check that it's running, then reload."));