package sample

import (
	"fmt"
	"sync"
)

// Server represents a simple server.
type Server struct {
	addr string
	mu   sync.Mutex
}

// NewServer creates a new Server instance.
func NewServer(addr string) *Server {
	return &Server{addr: addr}
}

// Start starts the server and spawns a background goroutine.
func (s *Server) Start() {
	defer s.mu.Unlock()
	s.mu.Lock()

	// Launch a goroutine for background work
	go func() {
		fmt.Println("running background task")
	}()
}

// processItems processes a list of items using channels.
func processItems(items []string) []string {
	ch := make(chan string, len(items))
	for _, item := range items {
		ch <- item
	}
	close(ch)

	var result []string
	select {
	case v, ok := <-ch:
		if ok {
			result = append(result, v)
		}
	default:
		// channel empty
	}
	return result
}
