import { Editor } from "@monaco-editor/react";
import { useTheme } from "@ui/contexts/ThemeContext";

export function CodeEditor({ className, options, height, ...rest }: any) {
  const { resolvedTheme } = useTheme();

  return (
    <Editor
      defaultLanguage="json"
      defaultValue="{}"
      theme={resolvedTheme === "dark" ? "vs-dark" : "vs"}
      {...rest}
      height={height || "400px"}
      options={{
        wordWrap: "on",
        stickyScroll: {
          enabled: false,
        },
        minimap: {
          enabled: false,
        },
        scrollbar: {
          useShadows: false,
        },
        ...options,
      }}
      className={["border-border overflow-hidden rounded-sm", className].filter(Boolean).join(" ")}
    />
  );
}

export default CodeEditor;
