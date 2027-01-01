package main

import (
	"fmt"
	"os"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/usestrix/strix/tui/internal/app"
	"github.com/usestrix/strix/tui/internal/render"
	"github.com/usestrix/strix/tui/internal/theme"
)

func main() {
	app.SetVersion(os.Getenv("STRIX_VERSION"))
	render.DetectKittyGraphics()
	client, err := app.ConnectFromEnvironment()
	if err != nil {
		fmt.Fprintln(os.Stderr, "connect to BloodHunter backend:", err)
		os.Exit(1)
	}
	defer client.Close()
	if err := client.Handshake(); err != nil {
		fmt.Fprintln(os.Stderr, "negotiate BloodHunter TUI protocol:", err)
		os.Exit(1)
	}
	program := tea.NewProgram(app.New(client), tea.WithAltScreen(), tea.WithMouseCellMotion())
	restoreBackground := theme.UseBlackBackground(os.Stdout)
	finalModel, err := program.Run()
	// Not deferred: the os.Exit calls below would skip it.
	restoreBackground()
	if err != nil {
		fmt.Fprintln(os.Stderr, "run TUI:", err)
		os.Exit(1)
	}
	if model, ok := finalModel.(interface{ FatalError() error }); ok && model.FatalError() != nil {
		fmt.Fprintln(os.Stderr, "run TUI:", model.FatalError())
		os.Exit(1)
	}
}
