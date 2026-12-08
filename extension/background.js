// Clicking the toolbar icon opens the panel. Alt+A asks the panel to run Find.
chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(console.error);

chrome.commands.onCommand.addListener((command) => {
  if (command === "find") chrome.runtime.sendMessage({ type: "find-command" }).catch(() => {});
});
