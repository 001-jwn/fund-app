import { COLLECTIONS_ERROR, COLLECTIONS_LOADING, collectionsViewState } from "./collectionsView";

function NewsLine({ news }) {
  const close = `"${news.tail}`;
  return (
    <p className="row">
      {'"'}
      {news.url ? (
        <a href={news.url} target="_blank" rel="noopener noreferrer">{news.headline}</a>
      ) : (
        news.headline
      )}
      {close}
    </p>
  );
}

function CollectionBlock({ collection }) {
  return (
    <article className="card">
      {collection.name ? <h3>{collection.name}</h3> : null}
      {collection.subtitle ? <p className="row">{collection.subtitle}</p> : null}
      {collection.updatedLabel ? <p className="row">{collection.updatedLabel}</p> : null}
      {collection.helper ? <p className="helper">{collection.helper}</p> : null}
      {collection.items.map((item, index) => (
        <div key={`${item.title}-${index}`}>
          {item.title ? (
            <p className="row">
              <b>{item.title}</b>
            </p>
          ) : null}
          {item.news ? <NewsLine news={item.news} /> : null}
          {!item.news && item.factLine ? <p className="row">{item.factLine}</p> : null}
        </div>
      ))}
    </article>
  );
}

export default function CollectionsSection({ data, loading, error, cardsError, onRetry }) {
  const view = collectionsViewState({ loading, error, cardsError, data });
  if (view.mode === "hidden") return null;
  if (view.mode === "loading") return <p>{COLLECTIONS_LOADING}</p>;
  if (view.mode === "error") {
    return (
      <div className="state">
        <p>{COLLECTIONS_ERROR}</p>
        <button type="button" className="primary" onClick={onRetry}>Try again</button>
      </div>
    );
  }
  return (
    <div>
      {view.sections.map((section, sectionIndex) => (
        <section key={`${section.interest}-${sectionIndex}`}>
          <h2>{section.interest}</h2>
          {section.collections.map((collection, index) => (
            <CollectionBlock key={`${collection.id}-${index}`} collection={collection} />
          ))}
        </section>
      ))}
    </div>
  );
}
