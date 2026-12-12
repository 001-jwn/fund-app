import { useState } from "react";
import { Pressable, Text, TextInput, View } from "react-native";
import {
  filterPillGroups,
  groupsOf,
  isGroupFullySelected,
  toggleGroupPills,
  togglePill,
} from "./interestPills";

export default function InterestPillPicker({ groups, selected, onChange, colors }) {
  const [query, setQuery] = useState("");
  const list = groupsOf(groups);
  const visible = filterPillGroups(list, query);
  const chosen = Array.isArray(selected) ? selected : [];
  const total = list.reduce((sum, group) => sum + (Array.isArray(group.pills) ? group.pills.length : 0), 0);
  const palette = colors || {};

  return (
    <View>
      <View style={styles.countRow}>
        <View style={styles.countBadge}>
          <Text style={styles.countText}>{chosen.length} selected</Text>
        </View>
      </View>
      <View style={styles.searchRow}>
        <TextInput
          value={query}
          onChangeText={setQuery}
          placeholder={`Search ${total} interests...`}
          placeholderTextColor={palette.muted || "#A8A29E"}
          accessibilityLabel={`Search ${total} interests`}
          autoCorrect={false}
          autoCapitalize="none"
          style={[styles.search, {
            borderColor: palette.cardBorder || "#E8DFD1",
            backgroundColor: palette.card || "#FFFFFF",
            color: palette.text || "#1A1714",
          }]}
        />
        {query ? (
          <Pressable
            onPress={() => setQuery("")}
            accessibilityRole="button"
            accessibilityLabel="Clear search"
            style={styles.clearBtn}
          >
            <Text style={[styles.clearText, { color: palette.secondary || "#78716C" }]}>Clear</Text>
          </Pressable>
        ) : null}
      </View>
      {visible.map((group) => {
        const pills = Array.isArray(group.pills) ? group.pills : [];
        const selectedInGroup = pills.filter((pill) => chosen.includes(pill.slug)).length;
        const full = isGroupFullySelected(chosen, group);
        return (
          <View key={group.slug} style={styles.group} accessibilityLabel={group.label}>
            <View style={styles.groupHead}>
              <Text style={[styles.groupTitle, { color: palette.text || "#1A1714" }]}>
                {group.emoji ? `${group.emoji} ` : ""}
                {group.label}
                <Text style={{ color: palette.secondary || "#78716C", fontWeight: "600" }}>
                  {`  ${selectedInGroup}/${pills.length}`}
                </Text>
              </Text>
              <Pressable
                onPress={() => onChange(toggleGroupPills(chosen, group))}
                accessibilityRole="button"
                accessibilityLabel={full ? `Clear ${group.label}` : `Select all ${group.label}`}
                hitSlop={8}
              >
                <Text style={[styles.groupAction, { color: palette.link || "#C2410C" }]}>
                  {full ? "Clear" : "Select all"}
                </Text>
              </Pressable>
            </View>
            <View style={styles.wrap}>
              {pills.map((pill) => {
                const on = chosen.includes(pill.slug);
                const count = Number(pill.stock_count);
                return (
                  <Pressable
                    key={pill.slug}
                    onPress={() => onChange(togglePill(chosen, pill.slug))}
                    accessibilityRole="button"
                    accessibilityState={{ selected: on }}
                    accessibilityLabel={count > 0 ? `${pill.label}, ${count} companies` : pill.label}
                    style={[styles.chip, {
                      borderWidth: on ? 2 : 1,
                      borderColor: on ? "#EA580C" : (palette.cardBorder || "#E8DFD1"),
                      backgroundColor: on ? (palette.moneyBg || "#FFF3EB") : (palette.card || "#FFFFFF"),
                    }]}
                  >
                    {pill.emoji ? <Text style={styles.chipEmoji}>{pill.emoji}</Text> : null}
                    <Text style={[styles.chipLabel, { color: palette.text || "#1A1714" }]}>{pill.label}</Text>
                    {count > 0 ? (
                      <Text style={[styles.chipCount, { color: palette.muted || "#A8A29E" }]}>{count}</Text>
                    ) : null}
                  </Pressable>
                );
              })}
            </View>
          </View>
        );
      })}
      {visible.length === 0 ? (
        <Text style={[styles.empty, { color: palette.secondary || "#78716C" }]}>No interests match that search.</Text>
      ) : null}
    </View>
  );
}

const styles = {
  countRow: { flexDirection: "row", marginBottom: 8 },
  countBadge: {
    backgroundColor: "#EA580C",
    borderRadius: 999,
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  countText: { color: "#FFFFFF", fontSize: 13, fontWeight: "700" },
  searchRow: { flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 4 },
  search: {
    flex: 1,
    minHeight: 44,
    borderWidth: 1,
    borderRadius: 999,
    paddingHorizontal: 14,
    fontSize: 16,
  },
  clearBtn: { minHeight: 44, justifyContent: "center", paddingHorizontal: 4 },
  clearText: { fontSize: 14, fontWeight: "700" },
  group: { marginTop: 14 },
  groupHead: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
    marginBottom: 8,
  },
  groupTitle: { flex: 1, fontSize: 16, fontWeight: "700" },
  groupAction: { fontSize: 14, fontWeight: "700" },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderRadius: 999,
    paddingHorizontal: 12,
    paddingVertical: 8,
  },
  chipEmoji: { fontSize: 14 },
  chipLabel: { fontSize: 14, fontWeight: "600" },
  chipCount: { fontSize: 12, fontWeight: "600" },
  empty: { marginTop: 8, fontSize: 15 },
};
