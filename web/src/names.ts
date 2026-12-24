/** How a comic is named where there is one line or two for it. */
import { strings } from './strings'

export interface Named {
  title: string | null
  series: string | null
  volume: string | null
  number: string | null
  file_name: string
}

/** The volume and number within a series, as far as they are known. */
function numbers({ series, volume, number }: Named, manga: boolean): string {
  if (!series) return ''
  const words = strings.names
  return [
    volume && words.volume(volume),
    number && (manga ? words.chapter(number) : words.issue(number)),
  ]
    .filter(Boolean)
    .join(' ')
}

interface Names {
  title: string
  detail?: string
  series?: string
  /** The volume and number that end the place in the series, wherever it is said above. */
  numbering?: string
}

/** Its own title, or else its place in its series, or else its file's name. The server sorts
 * by title in the same three steps (`sort_keys` in `domain/search.py`): keep them in step.
 * The second line
 * is that place, under a title. The series is what a column beside the title says: the place,
 * or only the series' name where the title says the place already. */
export function names(comic: Named, manga: boolean): Names {
  const numbering = numbers(comic, manga) || undefined
  const within = [comic.series, numbering].filter(Boolean).join(' ')
  if (comic.title) {
    const place = within || undefined
    return { title: comic.title, detail: place, series: place, numbering }
  }
  return { title: within || comic.file_name, series: comic.series || undefined, numbering }
}
