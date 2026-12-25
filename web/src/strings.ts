/** Every word the web app shows, and how an error becomes words. */
import { ApiError } from './api'

export const strings = {
  appName: 'Tankobox',
  loading: 'Loading…',
  notLoaded: 'Not loaded',
  tryAgain: 'Try again',
  signOut: 'Sign out',
  allRequired: 'All fields are required.',
  plainHttp:
    'This connection is not encrypted, so others on the network could read your password. If Tankobox can be reached from outside your own network, put it behind HTTPS, for example with a reverse proxy.',
  setup: {
    title: 'Create your admin account',
    codeHelp:
      'Tankobox printed a one-time setup code in its log when it started. To see the log, run this with your container’s name:',
    logCommand: 'docker logs tankobox',
    code: 'Setup code',
    username: 'Username',
    password: 'Password',
    passwordHint: 'Use at least 12 characters.',
    submit: 'Create account',
    submitting: 'Creating account…',
    missingCode: 'Enter the setup code from the log.',
    wrongCode: 'That setup code is not right. The log shows the one from the latest start.',
    badUsername: 'Enter a username of 1 to 64 characters.',
    badPassword: 'The password needs at least 12 characters, and at most 1024.',
  },
  login: {
    title: 'Sign in',
    username: 'Username',
    password: 'Password',
    submit: 'Sign in',
    submitting: 'Signing in…',
    wrong: 'Wrong username or password.',
    missingUsername: 'Enter your username.',
    missingPassword: 'Enter your password.',
    forgot: 'Forgot the password? Run this in a terminal, with your container’s name:',
    resetCommand: 'docker exec -it tankobox tankobox reset-password',
  },
  libraries: {
    title: 'Libraries',
    none: 'You have no libraries yet.',
    add: 'Add a library',
  },
  library: {
    type: { comics: 'Comics', manga: 'Manga, read right to left' },
    comics: (n: number) => (n === 1 ? '1 comic' : `${n.toLocaleString('en')} comics`),
    in: 'in',
    offline:
      'This library is offline: Tankobox can’t find its files. Nothing has been removed. Check the drive or share, then scan again.',
    gone: (n: number) =>
      n === 1
        ? '1 comic is no longer in its folder.'
        : `${n.toLocaleString('en')} comics are no longer in their folders.`,
    markMissing: 'Mark as missing',
    markMissingHint:
      'If you removed them. Tankobox keeps their details and reading progress, and shows them as missing.',
    checkAgain: 'Check again',
    checkAgainHint:
      'If you didn’t. Put the files back or reconnect the drive, then check. Nothing is marked until you say so.',
    readOnly: 'Read-only.',
    browse: 'Browse comics',
    scanNow: 'Scan now',
    edit: 'Edit',
    remove: 'Remove',
    editTitle: (name: string) => `Edit “${name}”`,
    typeChange: 'Changing the type scans the library again, to re-read file names.',
    save: 'Save',
    cancel: 'Cancel',
    removeTitle: (name: string) => `Remove “${name}”?`,
    removeWarning:
      'Tankobox forgets this library, including reading progress. Your files are not deleted.',
    keep: 'Keep library',
    removeConfirm: 'Remove library',
  },
  add: {
    title: 'Where is your library?',
    local: 'On this computer',
    localHint: 'A folder that was shared with Tankobox when its container was started.',
    chosen: 'Folder:',
    changeFolder: 'Choose another folder',
    name: 'Name',
    missingName: 'Enter a name for the library.',
    submit: 'Add library',
    submitting: 'Adding…',
  },
  type: {
    legend: 'What is in it?',
    comics: 'Comics',
    manga: 'Manga',
    hints: {
      comics: 'Comics are read from left to right. Numbers in file names are issue numbers.',
      manga: 'Manga is read from right to left. File names are read as volumes and chapters.',
    },
  },
  folders: {
    pathLabel: 'Folder path',
    root: 'Libraries folder',
    listLabel: 'Folders',
    help: 'Arrow keys move through the list, Enter opens a folder and the Left arrow goes up.',
    filter: 'Filter folders',
    loading: 'Loading folders…',
    empty: 'No folders inside this one',
    noMatch: 'No folders match',
    use: 'Use',
    openFirst: 'Open a folder to choose it',
    backToTop: 'Back to the top folder',
    nothingMounted:
      'Tankobox can’t see any folders yet. Add lines like these to the Tankobox service in your compose file, with the folder your comics are in before the colon:',
    compose: 'volumes:\n  - /path/to/your/comics:/libraries/comics',
    thenRestart: 'Then restart the container.',
    lookAgain: 'Look again',
  },
  scan: {
    running: 'Scanning…',
    waiting: 'Waiting to scan…',
    progressLabel: 'Scan progress',
    count: (done: number, total: number) =>
      `${done.toLocaleString('en')} of ${total.toLocaleString('en')}`,
    cancel: 'Cancel scan',
    ended: {
      done: 'The last scan finished.',
      done_with_errors: 'The last scan finished with problems.',
      failed: 'The last scan failed.',
      cancelled: 'The last scan was cancelled.',
    },
    failures: (n: number) => (n === 1 ? '1 item could not be read' : `${n} items could not be read`),
    moreFailures: (n: number) => `${n} more not shown.`,
    sayWaiting: (name: string) => `Scan of ${name} is waiting to start.`,
    sayStarted: (name: string) => `Scanning ${name}.`,
    sayPercent: (name: string, percent: number) => `Scanning ${name}: ${percent}% done.`,
    sayEnded: {
      done: (name: string) => `Scan of ${name} finished.`,
      done_with_errors: (name: string) => `Scan of ${name} finished with problems.`,
      failed: (name: string) => `Scan of ${name} failed.`,
      cancelled: (name: string) => `Scan of ${name} was cancelled.`,
    },
  },
  browse: {
    label: 'Comics',
    search: 'Search',
    tryAgain: 'Try again',
    view: 'View',
    views: { covers: 'Covers', list: 'List', series: 'Series' },
    seriesLabel: 'Series',
    allSeries: 'All series',
    noSeries: 'No series',
    seriesCount: (n: number) => `${n.toLocaleString('en')} series`,
    unread: (n: number) => `${n.toLocaleString('en')} unread`,
    pages: (n: number) => (n === 1 ? '1 page' : `${n.toLocaleString('en')} pages`),
    sort: 'Sort by',
    sorts: { series: 'Series', title: 'Title', added: 'Date added', last_read: 'Last read' },
    order: 'Order',
    names: { asc: 'A to Z', desc: 'Z to A' },
    times: { asc: 'Oldest first', desc: 'Newest first' },
    status: 'Show',
    all: 'All comics',
    statuses: {
      unread: 'Unread',
      in_progress: 'In progress',
      read: 'Read',
      missing: 'Missing',
      unreadable: 'Unreadable',
    },
    none: 'This library has no comics yet.',
    noneInSeries: 'This library has no comics in this series.',
    noneWithoutSeries: 'This library has no comics without a series.',
    noMatch: 'No comics match.',
    clear: 'Clear search and filter',
    // What a comic's cell says of it.
    missing: 'Missing: its file is gone',
    unreadable: 'Unreadable: it can’t be opened',
    read: 'Read',
    onPage: (page: number, count: number | null) =>
      count ? `Page ${page} of ${count}` : `Page ${page}`,
  },
  names: {
    volume: (volume: string) => `Vol. ${volume}`,
    issue: (number: string) => `#${number}`,
    chapter: (number: string) => `Ch. ${number}`,
  },
  comic: {
    back: (library: string) => `Back to ${library}`,
    details: 'Details',
    file: 'File',
    missing: 'Missing: its file is no longer in the folder.',
    unreadable: (reason: string | null) =>
      `Unreadable: ${reason || 'the file can’t be opened.'}`,
    notRead: 'Not read yet',
    read: 'Read',
    onPage: (page: number, count: number | null) =>
      count ? `Page ${page} of ${count}` : `Page ${page}`,
    markRead: 'Mark as read',
    markUnread: 'Mark as unread',
    remove: 'Remove from Tankobox',
    removeTitle: (name: string) => `Remove “${name}” from Tankobox?`,
    removeWarning:
      'Tankobox forgets this comic, including your reading progress. No file is deleted.',
    keep: 'Keep comic',
    removeConfirm: 'Remove comic',
    /** By the name the server gives a stored field. One not listed is shown as it is. */
    fields: {
      Series: 'Series',
      Volume: 'Volume',
      Number: 'Issue',
      Count: 'Number in series',
      Published: 'Published',
      AlternateSeries: 'Alternate series',
      AlternateNumber: 'Alternate number',
      AlternateCount: 'Number in alternate series',
      Summary: 'Summary',
      Notes: 'Notes',
      Writer: 'Writer',
      Penciller: 'Pencils',
      Inker: 'Inks',
      Colorist: 'Colours',
      Letterer: 'Lettering',
      CoverArtist: 'Cover artist',
      Editor: 'Editor',
      Translator: 'Translator',
      Publisher: 'Publisher',
      Imprint: 'Imprint',
      Genre: 'Genre',
      Tags: 'Tags',
      Characters: 'Characters',
      MainCharacterOrTeam: 'Main character or team',
      Teams: 'Teams',
      Locations: 'Locations',
      StoryArc: 'Story arc',
      StoryArcNumber: 'Place in story arc',
      SeriesGroup: 'Series group',
      Format: 'Publication format',
      BlackAndWhite: 'Black and white',
      LanguageISO: 'Language',
      AgeRating: 'Age rating',
      CommunityRating: 'Community rating',
      Review: 'Review',
      Web: 'Web address',
      ScanInformation: 'Scan notes',
      GTIN: 'Barcode (GTIN)',
    } as Record<string, string>,
    chapter: 'Chapter',
    direction: 'Reading direction',
    rightToLeft: 'Right to left',
    leftToRight: 'Left to right',
    path: 'Path',
    size: 'Size',
    bytes: (n: number) => (n === 1 ? '1 byte' : `${n} bytes`),
    pages: 'Pages',
    unknown: 'Not known',
    format: 'Format',
    formats: { cbz: 'CBZ', cbr: 'CBR', cb7: 'CB7', pdf: 'PDF', folder: 'Folder of images' },
    added: 'Added',
    modified: 'File changed',
  },
  notFound: {
    title: 'Page not found',
    back: 'Go to your libraries',
  },
  errors: {
    generic: 'Something went wrong. Try again; if it keeps happening, check the Tankobox log.',
    unreachable: 'Tankobox can’t be reached. Check that it is running, then try again.',
    busy: 'Tankobox is busy. Try again in a moment.',
    signedOut: 'You have been signed out. Sign in again.',
    refused: 'Tankobox refused this request. Reload the page and try again.',
    tooManyAttempts: 'Too many attempts. Wait 15 minutes, then try again.',
    /** By the code the server sends. */
    codes: {
      database_busy: 'Tankobox is busy. Try again in a moment.',
      job_not_found: 'That scan is no longer there.',
      job_not_cancellable: 'That scan had already ended.',
      job_not_retryable: 'Only a scan with problems can be tried again.',
    } as Record<string, string>,
  },
}

// The server writes these reasons for the person using it.
const SHOWN_AS_SENT = [404, 409, 422]

export function errorText(error: unknown): string {
  if (!(error instanceof ApiError)) return strings.errors.generic
  if (error.code && strings.errors.codes[error.code]) return strings.errors.codes[error.code]!
  if (error.status === 0) return strings.errors.unreachable
  if (error.status === 401) return strings.errors.signedOut
  if (error.status === 403) return strings.errors.refused
  if (error.status === 429) return strings.errors.tooManyAttempts
  if (error.status === 503) return strings.errors.busy
  // A request the server could not parse is our fault, and its words are for a programmer.
  if (SHOWN_AS_SENT.includes(error.status) && error.message && !error.message.startsWith('body.'))
    return error.message
  return strings.errors.generic
}
