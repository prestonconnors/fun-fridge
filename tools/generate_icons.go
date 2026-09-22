package main

import (
	"image"
	"image/color"
	"image/png"
	"os"
	"path/filepath"
)

var (
	background = color.RGBA{R: 7, G: 11, B: 18, A: 255}
	surface    = color.RGBA{R: 17, G: 25, B: 37, A: 255}
	border     = color.RGBA{R: 51, G: 70, B: 92, A: 255}
	blue       = color.RGBA{R: 69, G: 184, B: 255, A: 255}
	white      = color.RGBA{R: 247, G: 251, B: 255, A: 255}
)

func main() {
	for _, size := range []int{192, 512} {
		if err := generate(size, filepath.Join("static", "icons", "icon-"+itoa(size)+".png")); err != nil {
			panic(err)
		}
	}
}

func generate(size int, output string) error {
	canvas := image.NewRGBA(image.Rect(0, 0, size, size))
	fill(canvas, background)
	roundedRect(canvas, scale(size, 0.10), scale(size, 0.10), scale(size, 0.90), scale(size, 0.90), scale(size, 0.11), surface)
	strokeRoundedRect(canvas, scale(size, 0.10), scale(size, 0.10), scale(size, 0.90), scale(size, 0.90), scale(size, 0.11), max(2, scale(size, 0.009)), border)

	// Weather at a glance: a bright sun with simple rays.
	cx, cy := scale(size, 0.32), scale(size, 0.32)
	radius := scale(size, 0.10)
	fillCircle(canvas, cx, cy, radius, blue)
	rayStart, rayEnd := scale(size, 0.15), scale(size, 0.20)
	lineWidth := max(2, scale(size, 0.016))
	for _, ray := range [][4]float64{
		{0.32, 0.17, 0.32, 0.12}, {0.32, 0.47, 0.32, 0.52},
		{0.17, 0.32, 0.12, 0.32}, {0.47, 0.32, 0.52, 0.32},
		{0.215, 0.215, 0.18, 0.18}, {0.425, 0.425, 0.46, 0.46},
		{0.425, 0.215, 0.46, 0.18}, {0.215, 0.425, 0.18, 0.46},
	} {
		line(canvas, scale(size, ray[0]), scale(size, ray[1]), scale(size, ray[2]), scale(size, ray[3]), lineWidth, blue)
	}
	_, _ = rayStart, rayEnd

	// Temperature card.
	roundedRect(canvas, scale(size, 0.58), scale(size, 0.20), scale(size, 0.79), scale(size, 0.43), scale(size, 0.035), blue)
	line(canvas, scale(size, 0.63), scale(size, 0.26), scale(size, 0.74), scale(size, 0.26), lineWidth, background)
	line(canvas, scale(size, 0.63), scale(size, 0.32), scale(size, 0.74), scale(size, 0.32), lineWidth, background)
	line(canvas, scale(size, 0.63), scale(size, 0.38), scale(size, 0.70), scale(size, 0.38), lineWidth, background)

	// Three transit arrival rows.
	for index, y := range []float64{0.58, 0.69, 0.80} {
		roundedRect(canvas, scale(size, 0.20), scale(size, y-0.035), scale(size, 0.31), scale(size, y+0.035), scale(size, 0.018), blue)
		line(canvas, scale(size, 0.37), scale(size, y), scale(size, 0.66), scale(size, y), lineWidth, white)
		end := 0.80 - float64(index)*0.025
		line(canvas, scale(size, 0.70), scale(size, y), scale(size, end), scale(size, y), lineWidth, blue)
	}

	file, err := os.Create(output)
	if err != nil {
		return err
	}
	defer file.Close()
	return png.Encode(file, canvas)
}

func fill(canvas *image.RGBA, value color.RGBA) {
	for y := canvas.Rect.Min.Y; y < canvas.Rect.Max.Y; y++ {
		for x := canvas.Rect.Min.X; x < canvas.Rect.Max.X; x++ {
			canvas.SetRGBA(x, y, value)
		}
	}
}

func roundedRect(canvas *image.RGBA, x0, y0, x1, y1, radius int, value color.RGBA) {
	for y := y0; y < y1; y++ {
		for x := x0; x < x1; x++ {
			if insideRoundedRect(x, y, x0, y0, x1, y1, radius) {
				canvas.SetRGBA(x, y, value)
			}
		}
	}
}

func strokeRoundedRect(canvas *image.RGBA, x0, y0, x1, y1, radius, width int, value color.RGBA) {
	for y := y0; y < y1; y++ {
		for x := x0; x < x1; x++ {
			outer := insideRoundedRect(x, y, x0, y0, x1, y1, radius)
			inner := insideRoundedRect(x, y, x0+width, y0+width, x1-width, y1-width, max(0, radius-width))
			if outer && !inner {
				canvas.SetRGBA(x, y, value)
			}
		}
	}
}

func insideRoundedRect(x, y, x0, y0, x1, y1, radius int) bool {
	if x >= x0+radius && x < x1-radius || y >= y0+radius && y < y1-radius {
		return true
	}
	cornerX := x0 + radius
	if x >= x1-radius {
		cornerX = x1 - radius - 1
	}
	cornerY := y0 + radius
	if y >= y1-radius {
		cornerY = y1 - radius - 1
	}
	dx, dy := x-cornerX, y-cornerY
	return dx*dx+dy*dy <= radius*radius
}

func fillCircle(canvas *image.RGBA, cx, cy, radius int, value color.RGBA) {
	for y := cy - radius; y <= cy+radius; y++ {
		for x := cx - radius; x <= cx+radius; x++ {
			dx, dy := x-cx, y-cy
			if dx*dx+dy*dy <= radius*radius {
				canvas.SetRGBA(x, y, value)
			}
		}
	}
}

func line(canvas *image.RGBA, x0, y0, x1, y1, width int, value color.RGBA) {
	dx, dy := abs(x1-x0), -abs(y1-y0)
	sx, sy := -1, -1
	if x0 < x1 {
		sx = 1
	}
	if y0 < y1 {
		sy = 1
	}
	err := dx + dy
	for {
		fillCircle(canvas, x0, y0, max(1, width/2), value)
		if x0 == x1 && y0 == y1 {
			break
		}
		e2 := 2 * err
		if e2 >= dy {
			err += dy
			x0 += sx
		}
		if e2 <= dx {
			err += dx
			y0 += sy
		}
	}
}

func scale(size int, fraction float64) int { return int(float64(size) * fraction) }

func abs(value int) int {
	if value < 0 {
		return -value
	}
	return value
}

func max(a, b int) int {
	if a > b {
		return a
	}
	return b
}

func itoa(value int) string {
	if value == 0 {
		return "0"
	}
	digits := make([]byte, 0, 10)
	for value > 0 {
		digits = append(digits, byte('0'+value%10))
		value /= 10
	}
	for left, right := 0, len(digits)-1; left < right; left, right = left+1, right-1 {
		digits[left], digits[right] = digits[right], digits[left]
	}
	return string(digits)
}
