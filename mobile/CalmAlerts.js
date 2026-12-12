import { useEffect, useMemo, useRef, useState } from "react";
import {
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import {
  ALERT_TYPE_OPTIONS,
  CALM_ALERTS_HELP,
  CALM_ALERTS_TITLE,
  CLOSE_LABEL,
  PREFERENCES_LOADING_NOTE,
  PREFERENCES_UNAVAILABLE_NOTE,
  QUIET_END_LABEL,
  QUIET_END_PRESETS,
  QUIET_HOURS_TITLE,
  QUIET_START_LABEL,
  QUIET_START_PRESETS,
  TRY_AGAIN_LABEL,
  calmCapNote,
  normalizePreferences,
  pushDeliveryNote,
  quietHourChoices,
  quietHoursSummary,
  timezoneLine,
} from "./alertsView";
import {
  getNotificationPreferences,
  putNotificationPreferences,
  registerPushToken,
} from "./api";
import { APPEARANCE } from "./theme";

export default function CalmAlerts({ open, userId, appearance, onClose }) {
  const colors = APPEARANCE[appearance] || APPEARANCE.day;
  const styles = useMemo(() => createSheetStyles(colors), [colors]);
  const [prefs, setPrefs] = useState(() => normalizePreferences(null));
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [status, setStatus] = useState("");
  const [reload, setReload] = useState(0);
  const saveSeq = useRef(0);

  useEffect(() => {
    if (!open || !userId) return undefined;
    let cancelled = false;
    setLoading(true);
    setUnavailable(false);
    setStatus("");
    registerPushToken(userId, "").catch(() => {});
    getNotificationPreferences(userId)
      .then((data) => {
        if (cancelled) return;
        setPrefs(normalizePreferences(data));
        setUnavailable(false);
        setStatus("");
      })
      .catch(() => {
        if (cancelled) return;
        setPrefs(normalizePreferences(null));
        setUnavailable(true);
        setStatus(PREFERENCES_UNAVAILABLE_NOTE);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, userId, reload]);

  async function update(patch) {
    if (!userId || loading || saving || unavailable) return;
    const previous = prefs;
    const seq = saveSeq.current + 1;
    saveSeq.current = seq;
    setPrefs(normalizePreferences({ ...previous, ...patch }));
    setSaving(true);
    setStatus("");
    try {
      const saved = await putNotificationPreferences(userId, patch);
      if (saveSeq.current !== seq) return;
      setPrefs(normalizePreferences({ ...previous, ...saved }));
      setUnavailable(false);
    } catch (err) {
      if (saveSeq.current !== seq) return;
      setPrefs(previous);
      setStatus(PREFERENCES_UNAVAILABLE_NOTE);
      if (!err || err.network || err.status === 404) setUnavailable(true);
    } finally {
      if (saveSeq.current === seq) setSaving(false);
    }
  }

  const locked = loading || saving || unavailable || !userId;
  const typesLocked = locked || prefs.enabled !== true;
  const note = loading ? PREFERENCES_LOADING_NOTE : status;
  const startChoices = quietHourChoices(QUIET_START_PRESETS, prefs.quiet_hours_start);
  const endChoices = quietHourChoices(QUIET_END_PRESETS, prefs.quiet_hours_end);

  return (
    <Modal visible={open} animationType="slide" transparent onRequestClose={onClose}>
      <View style={styles.backdrop}>
        <Pressable style={styles.dismiss} onPress={onClose} accessibilityRole="button" accessibilityLabel={CLOSE_LABEL} />
        <SafeAreaView edges={["bottom"]} style={styles.sheet}>
          <ScrollView contentContainerStyle={styles.content} bounces={false}>
            <View style={styles.head}>
              <Text style={styles.title}>{CALM_ALERTS_TITLE}</Text>
              <Pressable onPress={onClose} accessibilityRole="button" hitSlop={8}>
                <Text style={styles.close}>{CLOSE_LABEL}</Text>
              </Pressable>
            </View>

            {note ? <Text style={styles.status}>{note}</Text> : null}

            <View style={styles.row}>
              <View style={styles.rowCopy}>
                <Text style={styles.rowLabel}>{CALM_ALERTS_TITLE}</Text>
                <Text style={styles.rowHelp}>{CALM_ALERTS_HELP}</Text>
              </View>
              <Switch
                value={prefs.enabled === true}
                disabled={locked}
                onValueChange={(value) => update({ enabled: value })}
                trackColor={{ false: colors.deckPeek, true: colors.likeBg }}
                thumbColor="#FFFFFF"
                ios_backgroundColor={colors.deckPeek}
                accessibilityLabel={CALM_ALERTS_TITLE}
              />
            </View>

            {ALERT_TYPE_OPTIONS.map((option) => (
              <View key={option.key} style={[styles.row, typesLocked ? styles.dimmed : null]}>
                <Text style={styles.rowLabel}>{option.label}</Text>
                <Switch
                  value={prefs[option.key] === true}
                  disabled={typesLocked}
                  onValueChange={(value) => update({ [option.key]: value })}
                  trackColor={{ false: colors.deckPeek, true: colors.likeBg }}
                  thumbColor="#FFFFFF"
                  ios_backgroundColor={colors.deckPeek}
                  accessibilityLabel={option.label}
                />
              </View>
            ))}

            <Text style={styles.section}>{QUIET_HOURS_TITLE}</Text>
            <Text style={styles.help}>{quietHoursSummary(prefs.quiet_hours_start, prefs.quiet_hours_end)}</Text>
            <Text style={styles.fieldLabel}>{QUIET_START_LABEL}</Text>
            <View style={styles.pills}>
              {startChoices.map((choice) => {
                const selected = choice.value === prefs.quiet_hours_start;
                return (
                  <Pressable
                    key={choice.value}
                    style={[styles.pill, selected ? styles.pillOn : null, locked ? styles.dimmed : null]}
                    disabled={locked}
                    onPress={() => {
                      if (choice.value !== prefs.quiet_hours_start) update({ quiet_hours_start: choice.value });
                    }}
                    accessibilityRole="button"
                    accessibilityState={{ selected, disabled: locked }}
                  >
                    <Text style={[styles.pillText, selected ? styles.pillTextOn : null]}>{choice.label}</Text>
                  </Pressable>
                );
              })}
            </View>
            <Text style={styles.fieldLabel}>{QUIET_END_LABEL}</Text>
            <View style={styles.pills}>
              {endChoices.map((choice) => {
                const selected = choice.value === prefs.quiet_hours_end;
                return (
                  <Pressable
                    key={choice.value}
                    style={[styles.pill, selected ? styles.pillOn : null, locked ? styles.dimmed : null]}
                    disabled={locked}
                    onPress={() => {
                      if (choice.value !== prefs.quiet_hours_end) update({ quiet_hours_end: choice.value });
                    }}
                    accessibilityRole="button"
                    accessibilityState={{ selected, disabled: locked }}
                  >
                    <Text style={[styles.pillText, selected ? styles.pillTextOn : null]}>{choice.label}</Text>
                  </Pressable>
                );
              })}
            </View>
            <Text style={styles.help}>{timezoneLine(prefs.timezone)}</Text>

            <Text style={styles.note}>{calmCapNote(prefs.max_per_day)}</Text>
            <Text style={styles.note}>{pushDeliveryNote(prefs.has_push_token)}</Text>

            {unavailable ? (
              <Pressable
                style={[styles.retry, saving ? styles.dimmed : null]}
                disabled={saving}
                onPress={() => setReload((value) => value + 1)}
                accessibilityRole="button"
              >
                <Text style={styles.retryText}>{TRY_AGAIN_LABEL}</Text>
              </Pressable>
            ) : null}
          </ScrollView>
        </SafeAreaView>
      </View>
    </Modal>
  );
}

function createSheetStyles(colors) {
  return StyleSheet.create({
    backdrop: {
      flex: 1,
      justifyContent: "flex-end",
      backgroundColor: "rgba(0,0,0,0.45)",
    },
    dismiss: { flex: 1 },
    sheet: {
      backgroundColor: colors.canvas,
      borderTopLeftRadius: 22,
      borderTopRightRadius: 22,
      borderWidth: 1,
      borderColor: colors.cardBorder,
      maxHeight: "88%",
    },
    content: { paddingHorizontal: 16, paddingTop: 14, paddingBottom: 22 },
    head: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      marginBottom: 8,
    },
    title: { fontSize: 22, fontWeight: "700", color: colors.text },
    close: { fontSize: 14, fontWeight: "600", color: colors.secondary, paddingVertical: 6 },
    status: { color: colors.text, fontSize: 14, lineHeight: 20, marginBottom: 8 },
    row: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      gap: 12,
      backgroundColor: colors.card,
      borderWidth: 1,
      borderColor: colors.cardBorder,
      borderRadius: 16,
      paddingHorizontal: 12,
      paddingVertical: 12,
      marginTop: 8,
    },
    rowCopy: { flex: 1, minWidth: 0 },
    rowLabel: { fontSize: 16, fontWeight: "700", color: colors.text, flexShrink: 1 },
    rowHelp: { marginTop: 2, fontSize: 13, lineHeight: 18, color: colors.secondary },
    dimmed: { opacity: 0.42 },
    section: { marginTop: 18, fontSize: 16, fontWeight: "700", color: colors.text },
    help: { marginTop: 4, fontSize: 13, lineHeight: 18, color: colors.secondary },
    fieldLabel: { marginTop: 12, fontSize: 13, fontWeight: "700", color: colors.secondary },
    pills: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 8 },
    pill: {
      borderRadius: 999,
      borderWidth: 1,
      borderColor: colors.cardBorder,
      backgroundColor: colors.card,
      paddingHorizontal: 12,
      paddingVertical: 8,
    },
    pillOn: { backgroundColor: colors.switchActiveBg, borderColor: colors.switchActiveBg },
    pillText: { fontSize: 14, fontWeight: "600", color: colors.text },
    pillTextOn: { color: colors.switchActiveText },
    note: { marginTop: 12, fontSize: 13, lineHeight: 18, color: colors.secondary },
    retry: {
      marginTop: 16,
      backgroundColor: colors.likeBg,
      borderRadius: 12,
      alignItems: "center",
      paddingVertical: 12,
    },
    retryText: { color: "#FFFFFF", fontSize: 16, fontWeight: "700" },
  });
}
