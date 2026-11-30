  component OwlRule() {
    Spacer { height: owlUiRuleWidth; fill: width; background: alpha(muted, 0.35) }
  }
  component OwlHeading(context, label) {
    Column { fill: width; gap: 3
      Text { text: context; font: mono; fontSize: 11; color: accent }
      Text { font: sans; text: label; fontSize: owlUiTextTitle; bold: true; color: foreground }
      OwlRule {}
    }
  }
  component OwlChoice(label, active) {
    Column { fill: width; gap: 0; height: owlUiTouchMin
      Box { fill: width; height: owlUiTouchMin - owlUiMarkerWidth; align: center; background: active ? alpha(accent, 0.10) : alpha(surface, 0)
        Text { font: sans; text: label; color: active ? accent : foreground; fontSize: 12; align: center; fill: width; maxLines: 1 }
      }
      Spacer { fill: width; height: owlUiMarkerWidth; background: active ? accent : alpha(muted, 0) }
    }
  }
  component OwlDetail(label, valueText) {
    Grid { columns: 2; gap: 8
      Text { text: label; font: sans; fontSize: owlUiTextBody; fill: width }
      Text { text: valueText; font: mono; fontSize: 12; color: accent; fill: width; align: end }
    }
    OwlRule {}
  }
  component OwlAction(label, role) {
    Box { fill: width; height: owlUiTouchMin; align: center; padding: 6; background: role == "primary" ? accent : role == "disabled" ? surface : background; border: 1; borderColor: role == "danger" ? red : role == "disabled" ? muted : accent; radius: 2 * corners
      Text { text: label; font: sans; fontSize: owlUiTextBody; bold: role == "primary"; color: role == "primary" ? background : role == "danger" ? red : role == "disabled" ? muted : accent; fill: width; align: center }
    }
  }
  component OwlFeedback(label, tint) {
    Row { fill: width; height: 44; gap: 8; background: surface; align: center
      Spacer { width: owlUiMarkerWidth; height: 44; background: tint }
      Text { text: label; font: sans; color: tint; fontSize: owlUiTextBody }
    }
  }
  component OwlToggle(active) {
    Row { width: 64; height: 26; gap: 4; padding: 3; border: 1; borderColor: active ? accent : muted; align: center
      if active { Text { text: "ON"; font: mono; fontSize: 10; weight: 1; align: center } }
      Box { width: 24; height: 18; background: active ? accent : muted }
      if !active { Text { text: "OFF"; font: mono; fontSize: 10; weight: 1; align: center } }
    }
  }
  component OwlCheckbox(active) {
    Box { width: 22; height: 22; align: center; border: 1; borderColor: accent; background: active ? accent : background
      Text { text: active ? "✓" : ""; color: background; font: sans; align: center }
    }
  }
  component OwlMenuItem(label, glyph) {
    Row { fill: width; height: owlUiTouchMin; gap: owlUiSpaceMd; padding: [owlUiSpaceSm, 0]; align: center
      Text { text: glyph; font: sans; color: accent; fontSize: 16; width: 24; align: center }
      Text { text: label; font: sans; fontSize: owlUiTextBody; color: foreground }
    }
  }
  component OwlDialogHeading(label, description) {
    Column { fill: width; gap: owlUiSpaceSm
      Text { text: label; font: sans; fontSize: 18; bold: true }
      Text { text: description; font: sans; color: muted; fontSize: owlUiTextBody }
      OwlRule {}
    }
  }
  component OwlStatusHeading(label, description, tint) {
    Row { fill: width; gap: owlUiSpaceSm; align: center
      Spacer { width: owlUiMarkerWidth; height: 44; background: tint }
      Column { weight: 1; gap: 4
        Text { text: label; font: sans; fontSize: 20; bold: true; color: foreground }
        Text { text: description; font: sans; fontSize: owlUiTextBody; color: muted }
      }
    }
  }
  component OwlMetric(label, valueText, tint) {
    Column { fill: width; gap: 4
      Text { text: valueText; font: mono; fontSize: 23; color: tint }
      Text { text: label; font: sans; fontSize: 12; color: muted }
    }
  }
  component OwlStep(label, number, phase, duration) {
    Row { fill: width; gap: owlUiSpaceSm; align: center
      Text { text: str(number); font: mono; fontSize: 12; color: muted; width: 20 }
      Text { text: label; font: sans; fontSize: owlUiTextBody; weight: 1; color: phase == "pending" ? muted : foreground }
      if duration != "" { Text { text: duration; font: mono; fontSize: 11; color: muted } }
      Text { text: phase == "done" ? "✓" : phase == "failed" ? "×" : phase == "running" ? "●" : "○"; width: 20; color: phase == "done" ? green : phase == "failed" ? red : phase == "running" ? accent : muted }
    }
  }
  component OwlNavItem(label, active) {
    Row { fill: width; height: owlUiTouchMin; gap: owlUiSpaceSm; align: center; background: active ? alpha(accent, 0.10) : alpha(surface, 0)
      Spacer { width: owlUiMarkerWidth; height: owlUiTouchMin; background: active ? accent : alpha(accent, 0) }
      Text { text: label; font: sans; color: active ? accent : foreground; fontSize: owlUiTextBody }
    }
  }
  component OwlChangelogRow(label, reference) {
    Row { fill: width; gap: owlUiSpaceSm; align: start
      Text { text: label; font: sans; fontSize: owlUiTextBody; weight: 1 }
      if reference != "" { Text { text: reference; font: mono; fontSize: 12; color: accent } }
    }
  }
  component OwlLog(content) {
    Column { fill: width; padding: owlUiSpaceSm; gap: 4; background: surface
      Text { text: content; font: mono; fontSize: 12; maxLines: 100 }
    }
  }
