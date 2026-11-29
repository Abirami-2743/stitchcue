const words = () => state.config.languages[language()];

async function submit(text) {
  if (!text.trim()) return say("Say or type a question first.");
  $("heard").textContent = `Heard: "${text}"`;
  say("");
  try {
    // this page never creates or edits order details; it only runs commands
    const understood = await handleCommand(text, null, async () => say("Order updated."));
    if (!understood) say(`${words().ask_missed} ${words().ask_help}`);
  } catch (error) {
    say(error.message);
  }
}

async function start() {
  state.config = await api("/config");
  setupLanguage(() => say(words().ask_help));
  setupInput(submit);
  $("due").onclick = () => submit("What is due this week?");
  say(words().ask_help);
}

start().catch(() => say("Couldn't reach the server. Check that it's running, then reload."));