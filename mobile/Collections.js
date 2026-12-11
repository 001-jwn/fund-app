import { Linking, Pressable, Text, View } from "react-native";
import { COLLECTIONS_ERROR, COLLECTIONS_LOADING, collectionsViewState } from "./collectionsView";

function openNews(url, onLinkError) {
  Linking.openURL(url).catch(() => {
    if (onLinkError) onLinkError("Couldn't open that link. Try again.");
  });
}

function NewsLine({ news, styles, onLinkError }) {
  return (
    <Text style={styles.row}>
      {'"'}
      {news.url ? (
        <Text
          style={styles.link}
          accessibilityRole="link"
          onPress={() => openNews(news.url, onLinkError)}
        >
          {news.headline}
        </Text>
      ) : (
        news.headline
      )}
      {`"${news.tail}`}
    </Text>
  );
}

function CollectionBlock({ collection, styles, onLinkError }) {
  return (
    <View style={styles.card}>
      {collection.name ? <Text style={styles.company}>{collection.name}</Text> : null}
      {collection.subtitle ? <Text style={styles.row}>{collection.subtitle}</Text> : null}
      {collection.updatedLabel ? <Text style={styles.row}>{collection.updatedLabel}</Text> : null}
      {collection.helper ? <Text style={styles.helper}>{collection.helper}</Text> : null}
      {collection.items.map((item, index) => (
        <View key={`${item.title}-${index}`}>
          {item.title ? <Text style={[styles.row, styles.bold]}>{item.title}</Text> : null}
          {item.news ? (
            <NewsLine news={item.news} styles={styles} onLinkError={onLinkError} />
          ) : null}
          {!item.news && item.factLine ? <Text style={styles.row}>{item.factLine}</Text> : null}
        </View>
      ))}
    </View>
  );
}

export default function CollectionsSection({
  data,
  loading,
  error,
  cardsError,
  onRetry,
  styles,
  onLinkError,
}) {
  const view = collectionsViewState({ loading, error, cardsError, data });
  if (view.mode === "hidden") return null;
  if (view.mode === "loading") return <Text style={styles.body}>{COLLECTIONS_LOADING}</Text>;
  if (view.mode === "error") {
    return (
      <View style={styles.state}>
        <Text style={styles.body}>{COLLECTIONS_ERROR}</Text>
        <Pressable
          style={[styles.actionBtn, styles.primaryBtn]}
          onPress={onRetry}
          accessibilityRole="button"
        >
          <Text style={styles.primaryBtnText}>Try again</Text>
        </Pressable>
      </View>
    );
  }
  return (
    <View>
      {view.sections.map((section, sectionIndex) => (
        <View key={`${section.interest}-${sectionIndex}`}>
          <Text style={styles.heading}>{section.interest}</Text>
          {section.collections.map((collection, index) => (
            <CollectionBlock
              key={`${collection.id}-${index}`}
              collection={collection}
              styles={styles}
              onLinkError={onLinkError}
            />
          ))}
        </View>
      ))}
    </View>
  );
}
