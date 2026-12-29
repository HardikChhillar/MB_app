import os
import io
import re
import numpy as np
import cv2
import fitz  # PyMuPDF
from flask import Flask, request, render_template_string, redirect, url_for, jsonify, send_file, session
from pdf2image import convert_from_path
from PIL import Image
import pytesseract
import pandas as pd
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or os.urandom(32)  # set SECRET_KEY to keep sessions across restarts

if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

# --- ROUTES ---

@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        file = request.files.get("pdf_file")
        if file:
            filename = secure_filename(file.filename)
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)
            try:
                with fitz.open(filepath, filetype="pdf") as check:
                    if not check.is_pdf or len(check) == 0:
                        raise ValueError("empty")
            except Exception:
                os.remove(filepath)
                return "That file is not a readable PDF. Go back and choose a PDF.", 400
            session['current_pdf_path'] = filepath
            session['data_for_excel'] = []  # Initialize empty data collection
            return redirect(url_for("view_page", page_num=0))
    return render_template_string("""
   <!doctype html>
<html>
<head>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>PDF Measurement and Annotation Tool</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 20px; background-color: #f5f5f5; }
    .upload-container { 
      max-width: 500px; box-sizing: border-box; margin: 30px auto; padding: 24px; 
      border: 1px solid #ccc; background-color: white;
      box-shadow: 0 2px 5px rgba(0,0,0,0.1);
      border-radius: 8px;
    }
    h1 { text-align: center; color: #333; }
    .form-group { margin-bottom: 20px; }
    label { display: block; margin-bottom: 5px; font-weight: bold; }
    input[type="file"] { width: 100%; padding: 10px; border: 1px solid #ddd; border-radius: 4px; }
    button { 
      background-color: #4CAF50; color: white; padding: 12px 20px; 
      border: none; cursor: pointer; width: 100%; font-size: 16px;
      border-radius: 4px;
    }
    button:hover { background-color: #45a049; }
  </style>
</head>
<body>
  <div class="upload-container">
    <h1>PDF Measurement Tool</h1>
    <form method="post" enctype="multipart/form-data">
      <div class="form-group">
        <label for="pdf_file">Select a PDF file:</label>
        <input type="file" name="pdf_file" id="pdf_file" accept="application/pdf" required>
      </div>
       <button type="submit">Upload and Open</button>
    </form>
  </div>
</body>
</html>
    """)

@app.route("/page/<int:page_num>")
def view_page(page_num):
    if 'current_pdf_path' not in session:
        return redirect(url_for('index'))
    
    current_pdf_path = session['current_pdf_path']
    pdf_doc = fitz.open(current_pdf_path)
    total_pages = len(pdf_doc) if pdf_doc else 0
    
    return render_template_string("""
    <!doctype html>
    <html>
    <head>
  <meta name="viewport" content="width=device-width, initial-scale=1">
      <title>PDF Web Editor - Page {{ page_num + 1 }}</title>
      <style>
        body { font-family: Arial, sans-serif; margin: 20px; }
        #pdf-container {
          width: 90%; margin: auto; overflow-y: scroll; height: 70vh;
          border: 1px solid #ccc; padding: 10px; background: #f8f8f8;
        }
        canvas { border: 1px solid #000; display: block; margin: auto; }
        .button-bar { text-align: center; margin: 10px; }
        input, select, button { font-size: 16px; padding: 5px 10px; margin: 5px; }
        .status-bar { 
          text-align: left; padding: 5px; background: #f0f0f0; 
          border-top: 1px solid #ccc; position: fixed; bottom: 0; 
          width: 100%; left: 0;
        }
      </style>
    </head>
    <body>
      <h2>PDF Web Editor - Page {{ page_num + 1 }} of {{ total_pages }}</h2>
      
      <div class="button-bar">
        {% if page_num > 0 %}
          <a href="{{ url_for('view_page', page_num=page_num-1) }}"><button>Previous Page</button></a>
        {% else %}
          <button disabled>Previous Page</button>
        {% endif %}
        
        <input type="number" id="pageNumInput" min="1" max="{{ total_pages }}" value="{{ page_num + 1 }}">
        <button onclick="goToPage()">Go</button>
        
        {% if page_num < total_pages - 1 %}
          <a href="{{ url_for('view_page', page_num=page_num+1) }}"><button>Next Page</button></a>
        {% else %}
          <button disabled>Next Page</button>
        {% endif %}
      </div>
      
      <div class="button-bar">
        <button onclick="extractNumbers()" style="background-color: #ccffff;">Extract Numbers</button>
        <button onclick="clearSelections()" style="background-color: #ffcccc;">Clear Selections</button>
      </div>
      
      <!-- Controls for number extraction -->
      <div class="button-bar" id="numberControls">
        Type: <input type="text" id="typeInput" placeholder="e.g., GW">
        Base Name: <input type="text" id="baseNameInput" placeholder="e.g., EX">
        <button onclick="completeSelection()" style="background-color: #ccffcc;">Complete Selection</button>
      </div>
      
      <!-- Save options -->
      <div class="button-bar">
        <button onclick="saveAnnotatedPDF()" style="background-color: #ccccff;">Save Annotated PDF</button>
        <button onclick="saveExcelData()" style="background-color: #ccccff;">Save Excel Data</button>
      </div>
      
      <div id="pdf-container">
        <canvas id="pdfCanvas"></canvas>
      </div>
      
      <div class="status-bar" id="statusBar">Ready: Click 'Extract Numbers' to begin</div>
      
      <script>
        let mode = "number";
        let ocrBoxes = [];
        let canvas = document.getElementById("pdfCanvas");
        let ctx = canvas.getContext("2d");
        const pageNum = {{ page_num }};
        
        // Load the PDF page image from the server
        function loadPage() {
          updateStatus("Loading page...");
          fetch("{{ url_for('get_page_image', page_num=page_num) }}")
            .then(response => response.blob())
            .then(blob => {
              let url = URL.createObjectURL(blob);
              let img = new Image();
              img.onload = function() {
                canvas.width = img.width;
                canvas.height = img.height;
                ctx.drawImage(img, 0, 0);
                // If OCR boxes are already present, redraw them.
                drawBoxes();
                updateStatus("Ready");
              }
              img.src = url;
            })
            .catch(error => {
              updateStatus("Error loading page: " + error);
            });
        }
        
        // Call OCR endpoint and store the boxes
        function extractNumbers() {
  updateStatus("Extracting numbers from page... Please wait.");
  fetch("{{ url_for('extract_numbers', page_num=page_num) }}")
    .then(response => response.json())
    .then(data => {
      // Check if data.boxes exists before using it
      if (data && data.boxes) {
        ocrBoxes = data.boxes.map(box => {
          box.selected = false;
          box.name = "";
          box.type = "";
          return box;
        });
        updateStatus(`Found ${ocrBoxes.length} numbers. Click on numbers to select/deselect them.`);
        drawBoxes();
        
        if (ocrBoxes.length === 0) {
          // Offer manual entry if no numbers found
          if (confirm("No numbers were automatically detected. Would you like to add numbers manually?")) {
            toggleManualEntry();
          }
        }
      } else {
        console.error("No boxes data returned", data);
        ocrBoxes = [];
        updateStatus("No numbers found. Try adding numbers manually.");
        toggleManualEntry(); // Automatically show manual entry
      }
    })
    .catch(error => {
      console.error("Error in extraction:", error);
      updateStatus("Error extracting numbers. Please try adding numbers manually.");
      toggleManualEntry(); // Automatically show manual entry
    });
}
        
        // Redraw the page image and overlay the boxes
        function drawBoxes() {
          // Redraw the image first
          loadPageImageOnly(function() {
            // Then overlay boxes
            ocrBoxes.forEach(function(box) {
              ctx.lineWidth = 2;
              ctx.strokeStyle = box.selected ? "red" : "green";
              ctx.strokeRect(box.x, box.y, box.w, box.h);
              if(box.selected && box.name) {
                ctx.fillStyle = "blue";
                ctx.font = "16px Arial";
                ctx.fillText(box.name, box.x + box.w + 5, box.y + box.h/2);
              }
            });
          });
        }
        
        // Helper: load the page image without overlaying boxes
        function loadPageImageOnly(callback) {
          fetch("{{ url_for('get_page_image', page_num=page_num) }}")
            .then(response => response.blob())
            .then(blob => {
              let url = URL.createObjectURL(blob);
              let img = new Image();
              img.onload = function() {
                ctx.clearRect(0,0,canvas.width, canvas.height);
                canvas.width = img.width;
                canvas.height = img.height;
                ctx.drawImage(img, 0, 0);
                callback();
              }
              img.src = url;
            });
        }
        
        // Canvas click handler
        canvas.addEventListener("click", function(event) {
          const rect = canvas.getBoundingClientRect();
          const x = event.clientX - rect.left;
          const y = event.clientY - rect.top;
          let changed = false;
          ocrBoxes.forEach(function(box) {
            if (x >= box.x && x <= box.x + box.w && y >= box.y && y <= box.y + box.h) {
              box.selected = !box.selected;
              changed = true;
            }
          });
          if(changed) {
            drawBoxes();
            const selectedCount = ocrBoxes.filter(box => box.selected).length;
            updateStatus(`Selected ${selectedCount} of ${ocrBoxes.length} numbers`);
          }
        });
        
        // Complete the selection with name and type
        function completeSelection() {
          let typeVal = document.getElementById("typeInput").value.trim();
          let baseName = document.getElementById("baseNameInput").value.trim();
          if(!typeVal) typeVal = "Unknown";
          if(!baseName) baseName = "Item";
          
          const selectedBoxes = ocrBoxes.filter(box => box.selected);
          if(selectedBoxes.length === 0) {
            alert("No numbers are selected. Please select numbers first.");
            return;
          }
          
          let count = 1;
          selectedBoxes.forEach(function(box) {
            box.name = baseName + count;
            box.type = typeVal;
            count++;
          });
          
          drawBoxes();
          
          // Save this data for export
          fetch("{{ url_for('save_selection_data') }}", {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
            },
            body: JSON.stringify({
              page: pageNum,
              boxes: selectedBoxes.map(box => ({
                type: box.type,
                name: box.name,
                value: box.text
              }))
            })
          })
          .then(response => response.json())
          .then(data => {
            updateStatus(`Named ${selectedBoxes.length} selections with base '${baseName}' and type '${typeVal}'`);
          });
        }
        
        // Clear all selections
        function clearSelections() {
          if(ocrBoxes.length > 0) {
            if(confirm("Clear all selections on this page?")) {
              ocrBoxes.forEach(box => {
                box.selected = false;
                box.name = "";
              });
              drawBoxes();
              updateStatus("All selections cleared");
            }
          }
        }
        
        // Go to specific page
        function goToPage() {
          const pageInput = document.getElementById("pageNumInput");
          const pageRequest = parseInt(pageInput.value);
          if(pageRequest >= 1 && pageRequest <= {{ total_pages }}) {
            window.location.href = "{{ url_for('view_page', page_num=0) }}".replace("0", pageRequest - 1);
          } else {
            alert("Invalid page number");
          }
        }
        
        // Save annotated PDF
        function saveAnnotatedPDF() {
          updateStatus("Saving annotated PDF...");
          fetch("{{ url_for('save_annotated_pdf', page_num=page_num) }}", {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
            },
            body: JSON.stringify({
              boxes: ocrBoxes.filter(box => box.selected && box.name)
            })
          })
          .then(response => response.blob())
          .then(blob => {
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = "annotated_pdf.pdf";
            document.body.appendChild(a);
            a.click();
            a.remove();
            updateStatus("PDF saved successfully");
          })
          .catch(error => {
            updateStatus("Error saving PDF: " + error);
          });
        }
        
        // Save Excel data
        function saveExcelData() {
          updateStatus("Preparing Excel data...");
          fetch("{{ url_for('save_excel_data') }}")
          .then(response => response.blob())
          .then(blob => {
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = "extracted_numbers.xlsx";
            document.body.appendChild(a);
            a.click();
            a.remove();
            updateStatus("Excel data saved successfully");
          })
          .catch(error => {
            updateStatus("Error saving Excel data: " + error);
          });
        }
        
        // Update status bar
        function updateStatus(message) {
          document.getElementById("statusBar").textContent = message;
        }
        
        // Initialize page
        window.onload = loadPage;
      </script>
    </body>
    </html>
    """, page_num=page_num, total_pages=total_pages)

@app.route("/get_page_image/<int:page_num>")
def get_page_image(page_num):
    if 'current_pdf_path' not in session:
        return "No PDF loaded", 400
    
    current_pdf_path = session['current_pdf_path']
    zoom = 1.5  # Same zoom factor as in Tkinter version
    
    try:
        # Convert one page to image
        pages = convert_from_path(current_pdf_path, first_page=page_num+1, last_page=page_num+1, dpi=72*zoom)
        if pages:
            img = pages[0]
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            buf.seek(0)
            return send_file(buf, mimetype="image/png")
    except Exception as e:
        return f"Error converting page: {str(e)}", 500
    return "No image", 404

@app.route("/extract_numbers/<int:page_num>")
def extract_numbers(page_num):
    if 'current_pdf_path' not in session:
        return jsonify({"error": "No PDF loaded", "boxes": []}), 400
    
    current_pdf_path = session['current_pdf_path']
    zoom = 1.5
    
    try:
        # First, extract text directly from PDF using PyMuPDF as a fallback
        # This will often work even when Tesseract is not available
        pdf_doc = fitz.open(current_pdf_path)
        page = pdf_doc[page_num]
        
        boxes = []
        
        # Improve PyMuPDF text extraction
        # Try with different extraction methods
        words = page.get_text("words")
        for word in words:
            text = word[4].strip()
            # Improve number detection regex
            if re.search(r'[-+]?\d*\.?\d+', text):
                # Convert coordinates to image space
                x = word[0] * zoom
                y = word[1] * zoom
                w = (word[2] - word[0]) * zoom
                h = (word[3] - word[1]) * zoom
                boxes.append({"x": x, "y": y, "w": w, "h": h, "text": text})
        
        # Log what we found with PyMuPDF
        logger.info(f"Found {len(boxes)} numbers using PyMuPDF")
        
        # If PyMuPDF found numbers, use those results - no need to try Tesseract
        if boxes:
            return jsonify({"boxes": boxes})
        
        # If PyMuPDF didn't find anything and Tesseract is available, try Tesseract
        if TESSERACT_AVAILABLE:
            try:
                # Convert PDF to image for OCR
                # Use memory buffering for Render compatibility
                with io.BytesIO() as pdf_buffer:
                    with open(current_pdf_path, 'rb') as pdf_file:
                        pdf_buffer.write(pdf_file.read())
                    pdf_buffer.seek(0)
                    
                    # Convert using buffer instead of file path
                    pages = convert_from_path(current_pdf_path, first_page=page_num+1, 
                                              last_page=page_num+1, dpi=72*zoom)
                    
                    if not pages:
                        logger.error("Failed to convert page to image")
                        return jsonify({"boxes": boxes})  # Return PyMuPDF results
                
                img = pages[0]
                
                # Convert PIL image to OpenCV format
                img_cv = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
                
                # Ensure the image is properly processed
                if img_cv is None or img_cv.size == 0:
                    logger.error("Invalid image data after conversion")
                    return jsonify({"boxes": boxes})  # Return PyMuPDF results
                    
                # Convert to grayscale
                gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)
                
                # Apply thresholding to make text more distinct
                _, binary = cv2.threshold(gray, 150, 255, cv2.THRESH_BINARY_INV)
                
                # Try to extract text with Tesseract
                data = pytesseract.image_to_data(gray, output_type=pytesseract.Output.DICT, config='--psm 6')
                
                for i in range(len(data['text'])):
                    text = data['text'][i].strip()
                    if text and re.search(r'[-+]?\d*\.?\d+', text):
                        x = int(data['left'][i])
                        y = int(data['top'][i])
                        w = int(data['width'][i])
                        h = int(data['height'][i])
                        boxes.append({"x": x, "y": y, "w": w, "h": h, "text": text})
                
                logger.info(f"Found {len(boxes)} numbers using Tesseract OCR")
            except Exception as tesseract_error:
                logger.error(f"Tesseract OCR error: {str(tesseract_error)}")
                # Continue with just PyMuPDF results
        
        # Always return a valid response with boxes array, even if empty
        return jsonify({"boxes": boxes})
        
    except Exception as e:
        logger.error(f"Number extraction error: {traceback.format_exc()}")
        # Return empty boxes array in case of error to prevent JavaScript errors
        return jsonify({"error": str(e), "boxes": []}), 500
        
@app.route("/save_selection_data", methods=["POST"])
def save_selection_data():
    if 'data_for_excel' not in session:
        session['data_for_excel'] = []
    
    data = request.json
    if data and 'boxes' in data:
        # Add page number to each item
        for box in data['boxes']:
            box['page'] = data.get('page', 0) + 1  # Make page 1-indexed for users
        
        # Append to session data
        current_data = session['data_for_excel']
        current_data.extend(data['boxes'])
        session['data_for_excel'] = current_data
        
        return jsonify({"status": "success", "count": len(data['boxes'])})
    
    return jsonify({"status": "error", "message": "Invalid data format"}), 400

@app.route("/save_annotated_pdf/<int:page_num>", methods=["POST"])
def save_annotated_pdf(page_num):
    if 'current_pdf_path' not in session:
        return "No PDF loaded", 400
    
    current_pdf_path = session['current_pdf_path']
    data = request.json
    
    try:
        # Open the PDF
        doc = fitz.open(current_pdf_path)
        page = doc[page_num]
        
        # Get the scale factors between display and PDF coordinates
        zoom = 1.5
        display_page = convert_from_path(current_pdf_path, first_page=page_num+1, last_page=page_num+1, dpi=72*zoom)[0]
        display_width, display_height = display_page.size
        
        original_width = page.rect.width
        original_height = page.rect.height
        
        scale_x = original_width / display_width
        scale_y = original_height / display_height
        
        # Apply annotations
        if data and 'boxes' in data:
            for box in data['boxes']:
                if box.get('selected', True) and box.get('name'):  # Default to True for selected if not present
                    # Convert to PDF coordinates
                    pdf_x = box['x'] * scale_x
                    pdf_y = box['y'] * scale_y
                    pdf_w = box['w'] * scale_x
                    pdf_h = box['h'] * scale_y
                    
                    # Draw rectangle around number
                    rect = fitz.Rect(pdf_x, pdf_y, pdf_x + pdf_w, pdf_y + pdf_h)
                    page.draw_rect(rect, color=(1, 0, 0), width=1)
                    
                    # Add name right beside the number
                    page.insert_text((pdf_x + pdf_w + 5, pdf_y + pdf_h/2), 
                                     box['name'], color=(0, 0, 1), fontsize=10)
        
        # Save to a temporary file
        temp_path = os.path.join(app.config['UPLOAD_FOLDER'], "temp_annotated.pdf")
        doc.save(temp_path)
        
        # Return the file as attachment
        return send_file(temp_path, as_attachment=True, download_name="annotated_pdf.pdf")
    except Exception as e:
        return f"Error annotating PDF: {str(e)}", 500

@app.route("/save_excel_data")
def save_excel_data():
    if 'data_for_excel' not in session or not session['data_for_excel']:
        return "No data available", 400
    
    try:
        # Create DataFrame from session data
        df = pd.DataFrame(session['data_for_excel'])
        
        # Save to BytesIO for download
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            df.to_excel(writer, index=False)
        
        output.seek(0)
        
        return send_file(output, 
                        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        as_attachment=True,
                        download_name="extracted_numbers.xlsx")
    except Exception as e:
        return f"Error creating Excel file: {str(e)}", 500

if __name__ == "__main__":
    app.run(debug=os.environ.get('FLASK_DEBUG') == '1')
