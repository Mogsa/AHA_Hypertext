// Types only, for `npm run typecheck`. Chrome never loads this file.

interface Window {
  /** Set by reader.js on AHA's own PDF reader page; content.js reads the page through it instead of the DOM. */
  AHA_READER?: {
    url: string;
    tabId: number | null;
    title: string;
    sections: () => { heading: string; id: string; text: string }[];
    [more: string]: unknown;
  };
}
