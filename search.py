import os  
result = []  
for root, dirs, files in os.walk(r'C:\\Users\\samatha\\Videos\\rme_workspace\\rme_workspace'):  
    for f in files:  
        if f.endswith(('.py', '.xml', '.json')):  
            try:  
                with open(os.path.join(root, f), 'r', encoding='utf-8', errors='replace') as fh:  
                    if 'doodad' in fh.read().lower():  
                        result.append(os.path.join(root, f))  
        except:  
            pass  
print(chr(10).join(result))  
