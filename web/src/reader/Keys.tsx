/** The keys of the reader, listed. */
import { Dialog } from '../components/Dialog'
import { strings } from '../strings'

const text = strings.reader.keys

interface Props {
  fullscreen: boolean
  onClose: () => void
}

export function Keys({ fullscreen, onClose }: Props) {
  const keys = text.list.filter(([key]) => fullscreen || key !== 'F')
  return (
    <Dialog title={text.title} onClose={onClose} atTitle>
      {(close) => (
        <>
          <dl className="keys">
            {keys.map(([key, does]) => (
              <div key={key}>
                <dt>
                  <kbd>{key}</kbd>
                </dt>
                <dd>{does}</dd>
              </div>
            ))}
          </dl>
          <div className="actions">
            <button type="button" onClick={close}>
              {text.done}
            </button>
          </div>
        </>
      )}
    </Dialog>
  )
}
