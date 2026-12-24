// Codec-free Creative Studio file sender. Receives an already-approved Windows file handle over private IPC.
package main

import (
	"bufio"
	"context"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/netip"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/pion/ice/v4"
	"github.com/pion/logging"
	"github.com/pion/webrtc/v4"
)

const label = "creative-studio-file-v1"
const maxFile int64 = 64 << 20
const chunk = 16384
const window int64 = 262144
const stun = "stun:stun.cloudflare.com:3478"

var safeID = regexp.MustCompile("^[A-Za-z0-9_-]{24}$")
var safeProof = regexp.MustCompile("^[a-f0-9]{48}$")
var candidate = regexp.MustCompile("(?i)^a=candidate:([A-Z0-9+/]{1,32}) 1 UDP ([0-9]{1,10}) ([0-9A-F:.]+) ([0-9]{1,5}) typ (host|srflx)(?: .{0,140})?$")
var session = regexp.MustCompile("^m=application [0-9]{1,5} UDP/DTLS/SCTP webrtc-datachannel$")
var shared = map[string]bool{".png": true, ".jpg": true, ".jpeg": true, ".webp": true, ".gif": true, ".wav": true, ".mp3": true, ".flac": true, ".ogg": true, ".m4a": true, ".mp4": true, ".webm": true, ".mov": true, ".glb": true, ".stl": true, ".obj": true, ".3mf": true, ".ply": true, ".splat": true, ".zip": true}
var localOrReserved = []netip.Prefix{netip.MustParsePrefix("100.64.0.0/10"), netip.MustParsePrefix("192.0.0.0/24"), netip.MustParsePrefix("192.0.2.0/24"), netip.MustParsePrefix("198.18.0.0/15"), netip.MustParsePrefix("198.51.100.0/24"), netip.MustParsePrefix("203.0.113.0/24"), netip.MustParsePrefix("240.0.0.0/4"), netip.MustParsePrefix("2001:db8::/32"), netip.MustParsePrefix("2001:2::/48"), netip.MustParsePrefix("64:ff9b::/96"), netip.MustParsePrefix("64:ff9b:1::/48"), netip.MustParsePrefix("2002::/16")}
var output = sync.Mutex{}

func emit(entry map[string]any) {
	output.Lock()
	defer output.Unlock()
	_ = json.NewEncoder(os.Stdout).Encode(entry)
}
func goodIP(value string) bool {
	addr, err := netip.ParseAddr(value)
	if err != nil || addr.Is4In6() || addr.Zone() != "" {
		return false
	}
	if !addr.IsGlobalUnicast() || addr.IsPrivate() {
		return false
	}
	for _, prefix := range localOrReserved {
		if prefix.Contains(addr) {
			return false
		}
	}
	return true
}
func sdpFilter(s string) (string, error) {
	if len(s) == 0 || len(s) > 24000 {
		return "", errors.New("bad signaling")
	}
	s = strings.ReplaceAll(s, "\r\n", "\n")
	for _, c := range s {
		if (c < 32 && c != '\n') || c >= 127 {
			return "", errors.New("bad signaling")
		}
	}
	lines := strings.Split(strings.TrimSpace(s), "\n")
	if len(lines) > 160 {
		return "", errors.New("bad signaling")
	}
	var out []string
	media, seen, n := 0, 0, 0
	for _, line := range lines {
		if len(line) > 1024 {
			return "", errors.New("bad signaling")
		}
		switch {
		case strings.HasPrefix(line, "m="):
			if !session.MatchString(line) {
				return "", errors.New("non-data channel")
			}
			media++
		case strings.HasPrefix(line, "a=candidate:"):
			seen++
			if seen > 24 {
				return "", errors.New("excess candidates")
			}
			f := candidate.FindStringSubmatch(line)
			if len(f) != 6 {
				continue
			}
			priority, e := strconv.ParseUint(f[2], 10, 32)
			if e != nil {
				continue
			}
			port, e := strconv.Atoi(f[4])
			if e != nil || port < 1024 || port > 65535 || !goodIP(f[3]) {
				continue
			}
			out = append(out, fmt.Sprintf("a=candidate:%s 1 UDP %d %s %d typ %s", f[1], priority, f[3], port, strings.ToLower(f[5])))
			n++
			continue
		case strings.HasPrefix(line, "a=remote-candidates:"):
			continue
		case strings.HasPrefix(line, "c="):
			line = "c=IN IP4 0.0.0.0"
		}
		out = append(out, line)
	}
	if media != 1 || n == 0 {
		return "", errors.New("no eligible route")
	}
	return strings.Join(out, "\r\n") + "\r\n", nil
}

type Command struct {
	Op, ID, SDP, Proof, Name string
	Handle                   uintptr
	Stun                     bool
}
type Control struct {
	Op, Proof, Sha256 string
	Bytes             int64
}
type transfer struct {
	id     string
	cancel context.CancelFunc
}

func stamp(f *os.File) (syscall.ByHandleFileInformation, error) {
	var r syscall.ByHandleFileInformation
	err := syscall.GetFileInformationByHandle(syscall.Handle(f.Fd()), &r)
	size := int64(r.FileSizeHigh)<<32 | int64(r.FileSizeLow)
	if err != nil || r.NumberOfLinks != 1 || size <= 0 || size > maxFile || r.FileAttributes&(syscall.FILE_ATTRIBUTE_REPARSE_POINT|syscall.FILE_ATTRIBUTE_DIRECTORY) != 0 {
		return r, errors.New("ineligible handle")
	}
	return r, nil
}
func compare(a, b syscall.ByHandleFileInformation) bool {
	return a.FileSizeHigh == b.FileSizeHigh && a.FileSizeLow == b.FileSizeLow && a.VolumeSerialNumber == b.VolumeSerialNumber && a.FileIndexHigh == b.FileIndexHigh && a.FileIndexLow == b.FileIndexLow && a.LastWriteTime == b.LastWriteTime && a.NumberOfLinks == b.NumberOfLinks
}
func await(ctx context.Context, wake <-chan struct{}, pred func() bool) bool {
	timer := time.NewTimer(12 * time.Second)
	defer timer.Stop()
	for !pred() {
		select {
		case <-ctx.Done():
			return false
		case <-timer.C:
			return false
		case <-wake:
		}
	}
	return ctx.Err() == nil
}
func run(ctx context.Context, job Command, f *os.File) error {
	if !safeProof.MatchString(job.Proof) || len(job.Name) < 1 || len(job.Name) > 180 || strings.ContainsAny(job.Name, "\\/:<>\n\r\t") || !shared[strings.ToLower(filepath.Ext(job.Name))] {
		return errors.New("ineligible name")
	}
	for _, r := range job.Name {
		if r < 32 || r == 127 {
			return errors.New("ineligible name")
		}
	}
	snap, err := stamp(f)
	if err != nil {
		return err
	}
	size := int64(snap.FileSizeHigh)<<32 | int64(snap.FileSizeLow)
	offer, err := sdpFilter(job.SDP)
	if err != nil {
		return err
	}
	cfg := webrtc.Configuration{}
	if job.Stun {
		cfg.ICEServers = []webrtc.ICEServer{{URLs: []string{stun}}}
	}
	settings := webrtc.SettingEngine{}
	settings.LoggerFactory = &logging.DefaultLoggerFactory{DefaultLogLevel: logging.LogLevelDisabled}
	settings.SetNetworkTypes([]webrtc.NetworkType{webrtc.NetworkTypeUDP4, webrtc.NetworkTypeUDP6})
	settings.SetICEMulticastDNSMode(ice.MulticastDNSModeDisabled)
	api := webrtc.NewAPI(webrtc.WithSettingEngine(settings), webrtc.WithMediaEngine(&webrtc.MediaEngine{}))
	pc, err := api.NewPeerConnection(cfg)
	if err != nil {
		return err
	}
	defer pc.Close()
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	var dcGuard = sync.Mutex{}
	var dc *webrtc.DataChannel
	var m = sync.Mutex{}
	hello, verified := false, false
	var sent, acked int64
	expected := ""
	wake := make(chan struct{}, 1)
	notify := func() {
		select {
		case wake <- struct{}{}:
		default:
		}
	}
	pc.OnDataChannel(func(ch *webrtc.DataChannel) {
		dcGuard.Lock()
		if dc != nil || ch.Label() != label || !ch.Ordered() || ch.MaxRetransmits() != nil || ch.MaxPacketLifeTime() != nil {
			dcGuard.Unlock()
			_ = ch.Close()
			cancel()
			return
		}
		dc = ch
		dcGuard.Unlock()
		ch.SetBufferedAmountLowThreshold(uint64(window / 2))
		ch.OnBufferedAmountLow(notify)
		ch.OnClose(cancel)
		ch.OnMessage(func(msg webrtc.DataChannelMessage) {
			if !msg.IsString || len(msg.Data) > 230 {
				cancel()
				return
			}
			var req Control
			if json.Unmarshal(msg.Data, &req) != nil {
				cancel()
				return
			}
			m.Lock()
			defer m.Unlock()
			switch {
			case !hello && req.Op == "hello":
				if subtle.ConstantTimeCompare([]byte(req.Proof), []byte(job.Proof)) != 1 {
					cancel()
					return
				}
				hello = true
				job.Proof = ""
			case hello && req.Op == "ack":
				if req.Bytes < acked || req.Bytes > sent {
					cancel()
					return
				}
				acked = req.Bytes
			case hello && req.Op == "verified":
				if expected == "" || acked != sent || subtle.ConstantTimeCompare([]byte(expected), []byte(req.Sha256)) != 1 {
					cancel()
					return
				}
				verified = true
			default:
				cancel()
				return
			}
			notify()
		})
	})
	if err = pc.SetRemoteDescription(webrtc.SessionDescription{Type: webrtc.SDPTypeOffer, SDP: offer}); err != nil {
		return err
	}
	answer, err := pc.CreateAnswer(nil)
	if err != nil {
		return err
	}
	complete := webrtc.GatheringCompletePromise(pc)
	if err = pc.SetLocalDescription(answer); err != nil {
		return err
	}
	select {
	case <-complete:
	case <-time.After(9 * time.Second):
		return errors.New("gather timeout")
	case <-ctx.Done():
		return ctx.Err()
	}
	out, err := sdpFilter(pc.LocalDescription().SDP)
	if err != nil {
		return err
	}
	emit(map[string]any{"id": job.ID, "event": "answer", "sdp": out})
	if !await(ctx, wake, func() bool { m.Lock(); defer m.Unlock(); return hello }) {
		return errors.New("not authorized")
	}
	dcGuard.Lock()
	channel := dc
	dcGuard.Unlock()
	pair, err := pc.SCTP().Transport().ICETransport().GetSelectedCandidatePair()
	if err != nil || pair == nil || !goodIP(pair.Remote.Address) || pair.Remote.Typ == webrtc.ICECandidateTypeRelay || pair.Local.Typ == webrtc.ICECandidateTypeRelay {
		return errors.New("unverified route")
	}
	if now, e := stamp(f); e != nil || !compare(snap, now) {
		return errors.New("changed file")
	}
	meta, _ := json.Marshal(map[string]any{"op": "metadata", "name": job.Name, "size": size})
	if err = channel.SendText(string(meta)); err != nil {
		return err
	}
	digest := sha256.New()
	var block [chunk]byte
	for n := int64(0); n < size; {
		if !await(ctx, wake, func() bool {
			m.Lock()
			defer m.Unlock()
			return sent-acked < window && channel.BufferedAmount() < uint64(window)
		}) {
			return errors.New("interrupted")
		}
		toRead := min(int64(chunk), size-n)
		if _, err = io.ReadFull(f, block[:toRead]); err != nil {
			return err
		}
		part := block[:toRead]
		_, _ = digest.Write(part)
		n += toRead
		m.Lock()
		sent = n
		m.Unlock()
		if err = channel.Send(part); err != nil {
			return err
		}
	}
	if now, e := stamp(f); e != nil || !compare(snap, now) {
		return errors.New("changed file")
	}
	hash := hex.EncodeToString(digest.Sum(nil))
	m.Lock()
	expected = hash
	m.Unlock()
	final, _ := json.Marshal(map[string]any{"op": "complete", "bytes": size, "sha256": hash})
	if err = channel.SendText(string(final)); err != nil {
		return err
	}
	if !await(ctx, wake, func() bool { m.Lock(); defer m.Unlock(); return verified }) {
		return errors.New("unverified receipt")
	}
	return nil
}
func main() {
	if len(os.Args) != 2 || os.Args[1] != "--worker" {
		os.Exit(2)
	}
	scanner := bufio.NewScanner(os.Stdin)
	scanner.Buffer(make([]byte, 4096), 52000)
	var mu sync.Mutex
	var active *transfer
	var wg sync.WaitGroup
	emit(map[string]any{"event": "ready", "version": 1})
	for scanner.Scan() {
		var cmd Command
		if json.Unmarshal(scanner.Bytes(), &cmd) != nil {
			continue
		}
		if cmd.Op == "shutdown" {
			break
		}
		if !safeID.MatchString(cmd.ID) {
			continue
		}
		mu.Lock()
		switch cmd.Op {
		case "cancel":
			if active != nil && active.id == cmd.ID {
				active.cancel()
			}
		case "start":
			if active != nil || cmd.Handle == 0 {
				if cmd.Handle != 0 {
					_ = syscall.CloseHandle(syscall.Handle(cmd.Handle))
				}
				emit(map[string]any{"id": cmd.ID, "event": "failed"})
				break
			}
			f := os.NewFile(cmd.Handle, "approved-output")
			if f == nil {
				emit(map[string]any{"id": cmd.ID, "event": "failed"})
				break
			}
			ctx, cancel := context.WithTimeout(context.Background(), 240*time.Second)
			active = &transfer{cmd.ID, cancel}
			wg.Go(func() {
				err := run(ctx, cmd, f)
				_ = f.Close()
				cancel()
				mu.Lock()
				active = nil
				mu.Unlock()
				result := "finished"
				if err != nil {
					result = "failed"
				}
				emit(map[string]any{"id": cmd.ID, "event": result})
			})
		}
		mu.Unlock()
	}
	mu.Lock()
	if active != nil {
		active.cancel()
	}
	mu.Unlock()
	wg.Wait()
}
