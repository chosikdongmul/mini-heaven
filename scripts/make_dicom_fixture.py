r"""시험 재료: 합성 CT 같은 16비트 흑백 DICOM(JPEG 2000 무손실 압축, 밝기 창 있음). 실제 환자 정보 없음.

    python scripts\make_dicom_fixture.py "tests\fixtures\images\가슴 CT 단면 🩻.dcm"
"""
import sys
from pathlib import Path

import numpy as np
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, JPEG2000Lossless, generate_uid

out = Path(sys.argv[1])
n = 128
y, x = np.mgrid[0:n, 0:n]
r = np.hypot(x - n / 2, y - n / 2)
hu = np.full((n, n), -1000.0)          # 공기
hu[r < 56] = 40                         # 몸통(연부 조직)
hu[(r < 56) & (r > 50)] = 900           # 뼈 테두리
hu[(np.hypot(x - 45, y - 60) < 14) | (np.hypot(x - 83, y - 60) < 14)] = -800  # 폐
stored = (hu + 1024).astype(np.uint16)  # Rescale: HU = 저장값 - 1024

meta = FileMetaDataset()
meta.MediaStorageSOPClassUID = CTImageStorage
meta.MediaStorageSOPInstanceUID = generate_uid()
meta.TransferSyntaxUID = ExplicitVRLittleEndian
ds = Dataset()
ds.file_meta = meta
ds.SOPClassUID, ds.SOPInstanceUID = CTImageStorage, meta.MediaStorageSOPInstanceUID
ds.StudyInstanceUID, ds.SeriesInstanceUID = generate_uid(), generate_uid()
ds.Modality = "CT"
ds.PatientName, ds.PatientID = "TEST^SAMPLE", "0000"
ds.Rows = ds.Columns = n
ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 12, 11, 0
ds.RescaleIntercept, ds.RescaleSlope = -1024, 1
ds.WindowCenter, ds.WindowWidth = 40, 400  # 연부 조직 창
ds.PixelData = stored.tobytes()
ds.compress(JPEG2000Lossless)
ds.save_as(out, enforce_file_format=True)
print(out.stat().st_size, "bytes")
