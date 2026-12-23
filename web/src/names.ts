/** How a comic is named where there is one line or two for it. */
import { strings } from './strings'

export interface Named {
  title: string | null
  series: string | null
  volume: string | null
  number: string | null
  file_name: string
}

/** The series with its volume and number, as far as they are known. */
function place({ series, volume, number }: Named, manga: boolean): string {
  if (!series) return ''
  const words = strings.names
  return [
    series,
    volume && words.volume(volume),
    number && (manga ? words.chapter(number) : words.issue(number)),
  ]
    .filter(Boolean)
    .join(' ')
}

/** Its own title, or else its place in its series, or else its file's name. The second line
 * is that place, under a title. */
export function names(comic: Named, manga: boolean): { title: string; detail?: string } {
  const within = place(comic, manga)
  if (comic.title) return { title: comic.title, detail: within || undefined }
  return { title: within || comic.file_name }
}
