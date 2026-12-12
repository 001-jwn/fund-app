import { useMemo, useState } from "react";
import { Linking, Pressable, StyleSheet, Text, View } from "react-native";
import {
  BROKER_DISCLOSURE_NOTE,
  BROKERS,
  buildBrokerStockUrl,
  getBrokerById,
  openInBrokerLabel,
} from "./brokers";
import { APPEARANCE } from "./theme";

export function openBrokerUrl(url, onError) {
  if (typeof url !== "string" || !url.startsWith("https://")) return;
  Linking.openURL(url).catch(() => {
    if (typeof onError === "function") onError("Couldn't open that broker link. Try again.");
  });
}

function brokerStyles(appearance) {
  const colors = APPEARANCE[appearance === "night" ? "night" : "day"];
  return StyleSheet.create({
    picker: { alignItems: "flex-start", marginTop: 4, marginBottom: 8 },
    pill: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      borderRadius: 999,
      paddingHorizontal: 12,
      paddingVertical: 6,
    },
    pillText: { color: colors.text, fontSize: 13, fontWeight: "700" },
    menu: {
      marginTop: 6,
      alignSelf: "stretch",
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      borderRadius: 14,
      padding: 4,
    },
    option: { borderRadius: 10, paddingHorizontal: 10, paddingVertical: 10 },
    optionOn: { backgroundColor: colors.moneyBg },
    optionText: { color: colors.text, fontSize: 16 },
    optionTextOn: { color: colors.moneyKicker, fontWeight: "700" },
    block: { marginTop: 8 },
    open: {
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      borderRadius: 10,
      paddingVertical: 10,
      paddingHorizontal: 12,
      alignItems: "center",
    },
    openText: { color: colors.link, fontSize: 16, fontWeight: "700" },
    note: { color: colors.secondary, fontSize: 13, lineHeight: 18, marginTop: 6 },
  });
}

export function BrokerPicker({ brokerId, appearance = "day", onChange }) {
  const [open, setOpen] = useState(false);
  const styles = useMemo(() => brokerStyles(appearance), [appearance]);
  const broker = getBrokerById(brokerId);
  return (
    <View style={styles.picker}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        onPress={() => setOpen((value) => !value)}
        style={styles.pill}
      >
        <Text style={styles.pillText}>{`Broker: ${broker.label} ▾`}</Text>
      </Pressable>
      {open ? (
        <View style={styles.menu} accessibilityRole="menu">
          {BROKERS.map((item) => {
            const selected = item.id === broker.id;
            return (
              <Pressable
                key={item.id}
                accessibilityRole="button"
                accessibilityState={{ selected }}
                onPress={() => {
                  onChange(item.id);
                  setOpen(false);
                }}
                style={[styles.option, selected ? styles.optionOn : null]}
              >
                <Text style={selected ? styles.optionTextOn : styles.optionText}>{item.label}</Text>
              </Pressable>
            );
          })}
        </View>
      ) : null}
    </View>
  );
}

export function BrokerOpenButton({ brokerId, ticker, appearance = "day", onError }) {
  const styles = useMemo(() => brokerStyles(appearance), [appearance]);
  const url = buildBrokerStockUrl(brokerId, ticker);
  if (!url || !url.startsWith("https://")) return null;
  const label = openInBrokerLabel(brokerId);
  return (
    <View style={styles.block}>
      <Pressable
        accessibilityRole="link"
        accessibilityLabel={label}
        onPress={() => openBrokerUrl(url, onError)}
        style={styles.open}
      >
        <Text style={styles.openText}>{label}</Text>
      </Pressable>
      <Text style={styles.note}>{BROKER_DISCLOSURE_NOTE}</Text>
    </View>
  );
}
