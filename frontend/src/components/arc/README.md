# Arc UI components

MIT source from the official [Arc UI repository](https://github.com/kuratlielia/uiarc),
retrieved 2026-12-18 from its public `main` branch registry. Copyright (c) 2026
Elia Kuratli. The full notice is in [LICENSE](LICENSE) and is shipped in
`public/assets/licenses/uiarc-MIT.txt`.

| Component | Upstream registry | Used in MAGI |
| --- | --- | --- |
| Command palette | [command-palette.json](https://github.com/kuratlielia/uiarc/blob/main/public/r/command-palette.json) | Project/page/action search, Ctrl/Cmd+K and `/` |
| Dialog | [dialog.json](https://github.com/kuratlielia/uiarc/blob/main/public/r/dialog.json) | Create project, add resource, review draft and run details |
| Segmented control | [segmented-control.json](https://github.com/kuratlielia/uiarc/blob/main/public/r/segmented-control.json) | Architecture Canvas/List view |
| Toast | [toast.json](https://github.com/kuratlielia/uiarc/blob/main/public/r/toast.json) | Dismissible action feedback |

`lib/motion-tokens.ts` comes from `arc-motion-tokens.json`. Dependencies are
`motion`, `@radix-ui/react-dialog` and the console's existing `lucide-react`.

Local adaptations add EN/VI copy, IME-safe command input, icons in view labels,
console class names, and a dialog portal container. `ConsoleDialog` restores focus
to buttons that open controlled dialogs. `styles/arc.css` maps the existing console
colors and geometry to Arc variables inside `.ops-app`; upstream global foundation
styles are not imported. Reduced-motion behavior remains in each component.

Run `npm run test:console` from `frontend/` for the build and browser checks.
