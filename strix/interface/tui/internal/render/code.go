package render

import (
	"path/filepath"
	"regexp"
	"strings"
	"sync"

	"github.com/alecthomas/chroma/v2"
	"github.com/alecthomas/chroma/v2/formatters"
	"github.com/alecthomas/chroma/v2/lexers"
	"github.com/usestrix/strix/tui/internal/theme"
)

// codeStyle builds the syntax colors from the theme, for whichever background
// the terminal has.
var codeStyle = sync.OnceValue(func() *chroma.Style {
	return chroma.MustNewStyle("bloodhunter", chroma.StyleEntries{
		chroma.Text:            theme.Hex(theme.Fg),
		chroma.Error:           theme.Hex(theme.Critical),
		chroma.Comment:         "italic " + theme.Hex(theme.Subtle),
		chroma.Keyword:         "bold " + theme.Hex(theme.Primary),
		chroma.NameFunction:    theme.Hex(theme.Low),
		chroma.NameBuiltin:     theme.Hex(theme.Low),
		chroma.NameClass:       theme.Hex(theme.Low),
		chroma.NameTag:         theme.Hex(theme.Primary),
		chroma.LiteralString:   theme.Hex(theme.Success),
		chroma.LiteralNumber:   theme.Hex(theme.Medium),
		chroma.GenericDeleted:  theme.Hex(theme.Critical),
		chroma.GenericInserted: theme.Hex(theme.Success),
	})
})

// HighlightCode ports the Python renderers' pygments highlighting: colorize
// code for the terminal using the theme colors, falling back to the plain
// text when the language is unknown or the highlighter fails.
func HighlightCode(code, language string) string {
	if strings.TrimSpace(code) == "" {
		return code
	}
	var lexer chroma.Lexer
	if language != "" {
		lexer = lexers.Get(language)
	}
	if lexer == nil {
		lexer = lexers.Analyse(code)
	}
	if lexer == nil {
		return Col(theme.Fg).Render(code)
	}
	lexer = chroma.Coalesce(lexer)
	style := codeStyle()
	formatter := formatters.Get("terminal256")
	iterator, err := lexer.Tokenise(nil, code)
	if err != nil {
		return Col(theme.Fg).Render(code)
	}
	var out strings.Builder
	if err := formatter.Format(&out, style, iterator); err != nil {
		return Col(theme.Fg).Render(code)
	}
	return strings.TrimSuffix(out.String(), "\n")
}

// languageForPath resolves a chroma language name from a file path, returning
// "" when the extension is unknown.
func languageForPath(path string) string {
	if path == "" {
		return ""
	}
	lexer := lexers.Match(filepath.Base(path))
	if lexer == nil {
		return ""
	}
	return lexer.Config().Name
}

// ParseFencedCode ports parse_fenced_code: strip a surrounding ``` fence and
// return the declared language (if any) and the inner code.
func ParseFencedCode(raw string) (language, code string) {
	trimmed := strings.TrimSpace(raw)
	if !strings.HasPrefix(trimmed, "```") {
		return "", raw
	}
	lines := strings.Split(trimmed, "\n")
	if len(lines) < 2 || strings.TrimSpace(lines[len(lines)-1]) != "```" {
		return "", raw
	}
	language = strings.TrimSpace(strings.TrimPrefix(lines[0], "```"))
	return language, strings.Join(lines[1:len(lines)-1], "\n")
}

// ParseFencedBlocks extracts consecutive fenced code blocks, keeping each
// language tag. Unfenced input remains a single block for legacy PoCs.
func ParseFencedBlocks(raw string) (blocks []struct{ Language, Code string }) {
	re := regexp.MustCompile("(?s)```([^\\n`]*)\\r?\\n(.*?)\\r?\\n?```")
	for _, match := range re.FindAllStringSubmatch(raw, -1) {
		code := strings.TrimSpace(match[2])
		if code != "" {
			info := strings.Fields(strings.TrimSpace(match[1]))
			language := ""
			if len(info) > 0 {
				language = info[0]
			}
			blocks = append(blocks, struct{ Language, Code string }{language, code})
		}
	}
	if len(blocks) == 0 {
		language, code := ParseFencedCode(raw)
		blocks = append(blocks, struct{ Language, Code string }{language, code})
	}
	return blocks
}
